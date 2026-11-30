// Offline diagnostics only: no production parameter or original timestamp edits.
struct AffineFit {double intercept,slope,rms;};
AffineFit affine(const vector<double>& t,const vector<double>& y){
    check(t.size()==y.size()&&!t.empty(),"Invalid affine data");
    Eigen::MatrixXd a(t.size(),2);Eigen::VectorXd b(t.size());
    for(size_t i=0;i<t.size();++i){a(i,0)=1;a(i,1)=t[i];b[i]=y[i];}
    const Eigen::Vector2d x=a.colPivHouseholderQr().solve(b);
    return {x[0],x[1],rms(b-a*x)};
}
void extraDiagnostics(const fs::path& input,const fs::path& out,const OrbitCatalog& catalog,const FrameOptions& frames,
    const sdrutc::Model& model,const Vector3& seed,const Vector3& reference,const Matrix3& ned,
    const vector<csv::Row>& positions,const vector<csv::Row>& innovations,const vector<DopplerObservation>& observations,
    const vector<csv::Row>& seeds,const vector<csv::Row>& ira,const vector<csv::Row>& blocks,const map<string,csv::Row>& original_phase){
    ofstream metrics(out/"diagnostic_metrics.csv");csv::write(metrics,{"metric","value","units"});
    auto metric=[&](const string& k,double v,const string& u){csv::write(metrics,{k,csv::number(v),u});cout<<k<<'='<<setprecision(17)<<v<<' '<<u<<'\n';};
    const double fsamp=static_cast<double>(model.sample_rate),t0=observations.front().time_s;
    optional<pair<int64_t,int64_t>> host_anchor;
    if(fs::exists(input/"capture.host_clock.json")){
        const auto j=smalljson::read((input/"capture.host_clock.json").string());
        host_anchor=pair<int64_t,int64_t>{sdrutc::integer(j.find("host_utc_anchor_ns")->text),sdrutc::integer(j.find("monotonic_anchor_ns")->text)};
    }
    ofstream basis(out/"timing_diagnostic_basis.txt");
    basis<<(host_anchor?"Callback timing hypotheses use the captured startup UTC plus monotonic elapsed time; raw wall UTC stays separate.\n":
        "Legacy recording without holdover sidecar: callback timing hypotheses use original wall UTC.\n")
        <<"Original RF observation UTC is never altered. Fitted time shifts are retrospective diagnostics, not calibrated corrections.\n";
    vector<double> block_times,delivery_late,delivery_deltas;
    const int64_t first_mono=sdrutc::integer(blocks.front().at("callback_enter_monotonic_raw_ns"));
    const int64_t first_utc=sdrutc::integer(blocks.front().at("callback_enter_utc_ns"));
    ofstream timeline(out/"callback_timeline.csv");
    csv::write(timeline,{"first_sample_time_s","callback_elapsed_s","delivery_excess_since_first_s","intercallback_s","intercallback_excess_s","utc_minus_monotonic_elapsed_s"});
    for(size_t i=0;i<blocks.size();++i){
        const double t=sdrutc::index(blocks[i].at("first_sample_index"))/fsamp;
        const auto mono=sdrutc::integer(blocks[i].at("callback_enter_monotonic_raw_ns"));
        const double elapsed=(mono-first_mono)/1e9,utc_elapsed=(sdrutc::integer(blocks[i].at("callback_enter_utc_ns"))-first_utc)/1e9;
        const double dt=i?(mono-sdrutc::integer(blocks[i-1].at("callback_enter_monotonic_raw_ns")))/1e9:0;
        const double expected=i?(sdrutc::index(blocks[i].at("first_sample_index"))-sdrutc::index(blocks[i-1].at("first_sample_index")))/fsamp:0;
        block_times.push_back(t);delivery_late.push_back(elapsed-t);if(i)delivery_deltas.push_back(dt-expected);
        csv::write(timeline,{csv::number(t),csv::number(elapsed),csv::number(elapsed-t),i?csv::number(dt):"",i?csv::number(dt-expected):"",csv::number(utc_elapsed-elapsed)});
    }
    const auto timing_fit=affine(block_times,delivery_late);
    metric("callback_delivery_excess_at_end_s",delivery_late.back(),"s");
    metric("callback_delivery_excess_slope_ppm",timing_fit.slope*1e6,"ppm of host elapsed time; not RF oscillator calibration");
    metric("callback_delivery_excess_fit_rms_s",timing_fit.rms,"s");
    metric("intercallback_excess_max_s",*max_element(delivery_deltas.begin(),delivery_deltas.end()),"s");
    metric("intercallback_excess_min_s",*min_element(delivery_deltas.begin(),delivery_deltas.end()),"s");
    metric("intercallback_excess_median_s",quantile(delivery_deltas,.5),"s");
    auto blockAt=[&](double t){
        const auto it=upper_bound(block_times.begin(),block_times.end(),t);
        return static_cast<size_t>(max<ptrdiff_t>(0,it-block_times.begin()-1));
    };
    auto deliveryAt=[&](double t){
        const auto i=blockAt(t);
        // FULL received block duration even when only a truncated final block was saved.
        const long double callback_utc=host_anchor?static_cast<long double>(host_anchor->first)+
            (sdrutc::integer(blocks[i].at("callback_enter_monotonic_raw_ns"))-host_anchor->second):
            static_cast<long double>(sdrutc::integer(blocks[i].at("callback_enter_utc_ns")));
        return static_cast<double>((callback_utc-model.anchor_ns)/1e9L)
            -(block_times[i]+n(blocks.front(),"num_samples")/fsamp);
    };
    vector<double> time,offsets,delta_seed,grad_n,grad_e,grad_t,lateness;
    map<string,vector<size_t>> by_sat;
    ofstream geometry(out/"measurement_diagnostics.csv"),trace(out/"position_trace.csv");
    csv::write(geometry,{"time_s","candidate_id","norad_id","measured_doppler_hz","reference_geometry_hz","seed_geometry_hz","reference_apparent_offset_hz","seed_minus_reference_geometry_hz","elevation_deg","sensitivity_north_hz_per_km","sensitivity_east_hz_per_km","time_sensitivity_hz_per_s","callback_lateness_s","estimated_oscillator_hz","prior_residual_hz","nis","recorded_accepted"});
    csv::write(trace,{"time_s","latitude_deg","longitude_deg","height_m","north_error_m","east_error_m","horizontal_error_m","ecef_error_m","north_from_seed_m","east_from_seed_m","norad_id","epsilon_ppm","oscillator_hz","drift_hz_per_s"});
    auto writePosition=[&](double t,const Vector3& p,const string& id,double eps,double drift){
        const auto g=ecefToGeodetic(p);const Vector3 error=ned*(p-reference),movement=ned*(p-seed);
        csv::write(trace,{csv::number(t),csv::number(g.latitude_rad*180/earth::Pi),csv::number(g.longitude_rad*180/earth::Pi),csv::number(g.height_m),csv::number(error.x()),csv::number(error.y()),csv::number(error.head<2>().norm()),csv::number((p-reference).norm()),csv::number(movement.x()),csv::number(movement.y()),id,csv::number(eps*1e6),csv::number(eps*Channel3NominalHz),csv::number(drift*Channel3NominalHz)});
    };
    writePosition(0,seed,"INITIAL_GUESS",0,0);
    ofstream observation_csv(out/"recorded_doppler_observations.csv");
    vector<string> columns={"candidate_id","source_channel","norad_id","time_s","utc_unix_s","nominal_frequency_hz","measured_rf_frequency_hz","measured_doppler_hz","ecef_x_m","ecef_y_m","ecef_z_m","ecef_vx_m_s","ecef_vy_m_s","ecef_vz_m_s","element_epoch_utc","navigation_ready"};
    for(const auto& key:sdrutc::columns())if(find(columns.begin(),columns.end(),key)==columns.end())columns.push_back(key);
    csv::write(observation_csv,columns);
    for(size_t i=0;i<observations.size();++i){
        const auto& o=observations[i];by_sat[o.satellite_id].push_back(i);
        const auto truth_prediction=predictDoppler(initial(reference,o.time_s),o.satellite,Channel3NominalHz,0);
        const auto seed_prediction=predictDoppler(initial(seed,o.time_s),o.satellite,Channel3NominalHz,0);
        const double off=o.measured_doppler_hz-truth_prediction.frequency_hz;
        const Eigen::RowVector3d local=truth_prediction.receiver_position_sensitivity*ned.transpose();
        auto frequencyAt=[&](double dt){const auto sat=temeToEcef(catalog.teme(o.satellite_id,o.utc_unix_s+dt),frames);return predictDoppler(initial(reference,o.time_s),sat,Channel3NominalHz,0).frequency_hz;};
        const double derivative=(frequencyAt(.05)-frequencyAt(-.05))/.1;
        time.push_back(o.time_s-t0);offsets.push_back(off);delta_seed.push_back(seed_prediction.frequency_hz-truth_prediction.frequency_hz);
        grad_n.push_back(local.x()*1000);grad_e.push_back(local.y()*1000);grad_t.push_back(derivative);lateness.push_back(deliveryAt(o.time_s));
        const Vector3 los=ned*truth_prediction.line_of_sight;
        csv::write(geometry,{csv::number(o.time_s),innovations[i].at("candidate_id"),o.satellite_id,csv::number(o.measured_doppler_hz),csv::number(truth_prediction.frequency_hz),csv::number(seed_prediction.frequency_hz),csv::number(off),csv::number(delta_seed.back()),csv::number(asin(clamp(-los.z(),-1.0,1.0))*180/earth::Pi),csv::number(grad_n.back()),csv::number(grad_e.back()),csv::number(derivative),csv::number(lateness.back()),csv::number(n(positions[i],"epsilon")*Channel3NominalHz),csv::number(n(innovations[i],"predicted_minus_measured_hz")),csv::number(n(innovations[i],"nis")),innovations[i].at("accepted")});
        writePosition(o.time_s,ecef(n(positions[i],"latitude_deg"),n(positions[i],"longitude_deg"),n(positions[i],"ellipsoidal_height_m")),o.satellite_id,n(positions[i],"epsilon"),n(positions[i],"epsilon_dot_s_inv"));
        csv::Row r=original_phase.at(innovations[i].at("candidate_id"));
        r["candidate_id"]=innovations[i].at("candidate_id");r["source_channel"]="3";r["norad_id"]=o.satellite_id;r["time_s"]=csv::number(o.time_s);r["utc_unix_s"]=csv::number(o.utc_unix_s);
        r["nominal_frequency_hz"]=csv::number(Channel3NominalHz);r["measured_rf_frequency_hz"]=csv::number(Channel3NominalHz+o.measured_doppler_hz);r["measured_doppler_hz"]=csv::number(o.measured_doppler_hz);
        const auto& sat=o.satellite;r["ecef_x_m"]=csv::number(sat.position_m.x());r["ecef_y_m"]=csv::number(sat.position_m.y());r["ecef_z_m"]=csv::number(sat.position_m.z());r["ecef_vx_m_s"]=csv::number(sat.velocity_m_s.x());r["ecef_vy_m_s"]=csv::number(sat.velocity_m_s.y());r["ecef_vz_m_s"]=csv::number(sat.velocity_m_s.z());
        r["element_epoch_utc"]=formatUtc(catalog.find(o.satellite_id).epoch_utc_s);r["navigation_ready"]="0";csv::write(observation_csv,columns,r);
    }
    const auto common_fit=affine(time,offsets),seed_fit=affine(time,delta_seed);
    metric("reference_common_affine_offset_rms_hz",common_fit.rms,"Hz; fitted on these same observations");
    metric("reference_common_bias_at_first_hz",common_fit.intercept,"Hz");metric("reference_common_drift_hz_per_s",common_fit.slope,"Hz/s");
    metric("seed_reference_geometry_rms_after_common_affine_hz",seed_fit.rms,"Hz");
    vector<size_t> accepted;vector<double> accepted_time,accepted_offsets,accepted_seed,accepted_prior;
    for(size_t i=0;i<innovations.size();++i)if(csv::get(innovations[i],"accepted")=="1"){
        accepted.push_back(i);accepted_time.push_back(time[i]);accepted_offsets.push_back(offsets[i]);accepted_seed.push_back(delta_seed[i]);
        if(i)accepted_prior.push_back(n(innovations[i],"predicted_minus_measured_hz"));
    }
    check(accepted.size()>=3,"Need at least three originally accepted measurements for accepted-only diagnostics");
    const auto accepted_fit=affine(accepted_time,accepted_offsets),accepted_seed_fit=affine(accepted_time,accepted_seed);
    metric("accepted_only_reference_affine_rms_hz",accepted_fit.rms,"Hz; excludes only original gate rejections");
    metric("accepted_only_seed_reference_affine_rms_hz",accepted_seed_fit.rms,"Hz");
    double prior_rss=0;for(auto v:accepted_prior)prior_rss+=v*v;
    metric("accepted_prior_residual_rms_after_first_hz",sqrt(prior_rss/accepted_prior.size()),"Hz");
    ofstream satellite_csv(out/"satellite_summary.csv");csv::write(satellite_csv,{"norad_id","count","first_time_s","last_time_s","arc_span_s","apparent_offset_at_first_hz","apparent_slope_hz_per_s","affine_fit_rms_hz","mean_apparent_offset_hz","original_accepted","original_rejected","accepted_affine_fit_rms_hz"});
    double separate_rss=0;
    for(const auto& [id,indices]:by_sat){vector<double> t,y;for(auto i:indices){t.push_back(time[i]-time[indices.front()]);y.push_back(offsets[i]);}
        const auto fit=affine(t,y);separate_rss+=fit.rms*fit.rms*t.size();
        vector<double> at,ay;for(auto i:indices)if(csv::get(innovations[i],"accepted")=="1"){at.push_back(time[i]);ay.push_back(offsets[i]);}
        csv::write(satellite_csv,{id,to_string(indices.size()),csv::number(t0+time[indices.front()]),csv::number(t0+time[indices.back()]),csv::number(t.back()),csv::number(fit.intercept),csv::number(fit.slope),csv::number(fit.rms),csv::number(average(y)),to_string(at.size()),to_string(indices.size()-at.size()),at.size()>=2?csv::number(affine(at,ay).rms):""});
    }
    metric("reference_separate_satellite_affine_rms_hz",sqrt(separate_rss/observations.size()),"Hz; extra fitted parameters");
    vector<double> pair_dt,pair_offset;
    ofstream pairs(out/"nearby_cross_satellite_pairs.csv");csv::write(pairs,{"first_time_s","second_time_s","first_norad","second_norad","delta_time_s","second_minus_first_reference_offset_hz"});
    for(size_t i=0;i<observations.size();++i)for(size_t j=i+1;j<observations.size()&&time[j]-time[i]<=1;++j)if(observations[i].satellite_id!=observations[j].satellite_id){
        pair_dt.push_back(time[j]-time[i]);pair_offset.push_back(offsets[j]-offsets[i]);csv::write(pairs,{csv::number(t0+time[i]),csv::number(t0+time[j]),observations[i].satellite_id,observations[j].satellite_id,csv::number(pair_dt.back()),csv::number(pair_offset.back())});
    }
    metric("cross_satellite_pairs_within_one_second",pair_dt.size(),"pairs");
    if(!pair_offset.empty()){metric("cross_satellite_offset_difference_median_hz",quantile(pair_offset,.5),"Hz; signed in reception order");vector<double> absdiff;for(auto d:pair_offset)absdiff.push_back(abs(d));metric("cross_satellite_offset_abs_difference_median_hz",quantile(absdiff,.5),"Hz");}
    // Project geometric position signatures out of a constant+linear common RF
    // bias. The SVD describes conditional geometry, not a measured error bound.
    Eigen::MatrixXd c(time.size(),2),g(time.size(),2);Eigen::VectorXd y(time.size());
    for(size_t i=0;i<time.size();++i){c(i,0)=1;c(i,1)=time[i]/300;g(i,0)=grad_n[i];g(i,1)=grad_e[i];y[i]=offsets[i];}
    const Eigen::MatrixXd projected=g-c*c.colPivHouseholderQr().solve(g);
    Eigen::JacobiSVD<Eigen::MatrixXd> svd(projected,Eigen::ComputeThinU|Eigen::ComputeThinV);
    metric("position_signature_strong_singular_hz_per_km",svd.singularValues()[0],"Hz/km");metric("position_signature_weak_singular_hz_per_km",svd.singularValues()[1],"Hz/km");
    metric("conditional_batch_weak_position_std_at_sigma100_m",100/svd.singularValues()[1]*1000,"m; independent errors and affine RF bias assumed");
    const Eigen::VectorXd residual=y-c*c.colPivHouseholderQr().solve(y);
    const Eigen::Vector2d shift=svd.solve(residual);
    metric("diagnostic_linear_batch_north_shift_from_reference_m",shift[0]*1000,"m; unvalidated reference-conditioned fit");
    metric("diagnostic_linear_batch_east_shift_from_reference_m",shift[1]*1000,"m; unvalidated reference-conditioned fit");
    metric("diagnostic_linear_batch_position_affine_rms_hz",rms(residual-projected*shift),"Hz; same-data fit");
    Eigen::MatrixXd ac(accepted.size(),2),ag(accepted.size(),2);Eigen::VectorXd av(accepted.size());
    for(size_t j=0;j<accepted.size();++j){const auto i=accepted[j];ac.row(j)=c.row(i);ag.row(j)=g.row(i);av[j]=offsets[i];}
    const Eigen::MatrixXd ap=ag-ac*ac.colPivHouseholderQr().solve(ag);
    Eigen::JacobiSVD<Eigen::MatrixXd> asvd(ap,Eigen::ComputeThinU|Eigen::ComputeThinV);
    const Eigen::VectorXd ar=av-ac*ac.colPivHouseholderQr().solve(av);const Eigen::Vector2d ashift=asvd.solve(ar);
    metric("accepted_conditional_batch_weak_position_std_sigma100_m",100/asvd.singularValues()[1]*1000,"m; assumes affine RF bias and independent errors");
    metric("accepted_linear_batch_north_shift_from_reference_m",ashift[0]*1000,"m; diagnostic fit only");
    metric("accepted_linear_batch_east_shift_from_reference_m",ashift[1]*1000,"m; diagnostic fit only");
    metric("accepted_linear_batch_affine_rms_hz",rms(ar-ap*ashift),"Hz; same-data fit");
    // Fixed-position timing hypotheses. Original UTC and observations remain
    // untouched. These same-data fits cannot certify a clock correction.
    ofstream sweep(out/"timing_hypothesis_sweep.csv");csv::write(sweep,{"use_callback_lateness","constant_time_shift_s","fitted_common_bias_hz","fitted_common_drift_hz_per_s","residual_rms_hz","accepted_only_bias_hz","accepted_only_drift_hz_per_s","accepted_only_residual_rms_hz"});
    for(int use_delivery:{0,1}){
        double best=INFINITY,best_shift=0,best_bias=0,best_drift=0;
        double accepted_best=INFINITY,accepted_best_shift=0;
        for(int step=-100;step<=100;++step){const double shift_s=step*.05;vector<double> offset;
            for(size_t i=0;i<observations.size();++i){const auto& o=observations[i];const double utc=o.utc_unix_s+shift_s+use_delivery*lateness[i];const auto sat=temeToEcef(catalog.teme(o.satellite_id,utc),frames);offset.push_back(o.measured_doppler_hz-predictDoppler(initial(reference,o.time_s),sat,Channel3NominalHz,0).frequency_hz);}
            vector<double> accepted_offset;for(auto i:accepted)accepted_offset.push_back(offset[i]);const auto afit=affine(accepted_time,accepted_offset);
            const auto fit=affine(time,offset);csv::write(sweep,{to_string(use_delivery),csv::number(shift_s),csv::number(fit.intercept),csv::number(fit.slope),csv::number(fit.rms),csv::number(afit.intercept),csv::number(afit.slope),csv::number(afit.rms)});
            if(fit.rms<best){best=fit.rms;best_shift=shift_s;best_bias=fit.intercept;best_drift=fit.slope;}
            if(afit.rms<accepted_best){accepted_best=afit.rms;accepted_best_shift=shift_s;}
        }
        const string key=use_delivery?"diagnostic_callback_time":"diagnostic_constant_time";
        metric(key+"_best_shift_s",best_shift,"s; same-data hypothesis fit, not calibrated UTC");metric(key+"_best_rms_hz",best,"Hz");metric(key+"_best_bias_hz",best_bias,"Hz");metric(key+"_best_drift_hz_per_s",best_drift,"Hz/s");
        metric(key+"_best_at_scan_boundary",abs(best_shift)>=4.999?1:0,"boolean");
        metric(key+"_accepted_best_shift_s",accepted_best_shift,"s; diagnostic, not calibrated correction");
        metric(key+"_accepted_best_rms_hz",accepted_best,"Hz");
        metric(key+"_accepted_best_at_scan_boundary",abs(accepted_best_shift)>=4.999?1:0,"boolean");
    }
    // Decoded 4-km spacecraft positions provide an additional timing diagnostic,
    // with quantization, orbit, payload-age and decoding uncertainty retained.
    map<string,csv::Row> packets;for(const auto& r:ira)packets.emplace(csv::get(r,"demod_id"),r);
    ofstream anchors(out/"ira_timing_diagnostics.csv");csv::write(anchors,{"time_s","norad_id","decoded_satellite_id","original_match_distance_m","best_along_orbit_time_shift_s","best_distance_m","callback_lateness_s","match_distance_using_callback_time_m"});
    for(const auto& row:seeds)if(csv::get(row,"position_match_status")=="eligible_position_match"){
        const auto& packet=packets.at(csv::get(row,"demod_id"));const Vector3 xyz=1000*Vector3(n(packet,"ecef_x_km"),n(packet,"ecef_y_km"),n(packet,"ecef_z_km"));
        const double t=n(row,"time_s"),utc=sdrutc::orbitSeconds(model.anchor_ns)+t,delay=deliveryAt(t);const string id=csv::get(row,"nearest_norad_id");
        double best=INFINITY,shift=0;
        for(int k=-500;k<=500;++k){const double dt=k*.01;const auto sat=temeToEcef(catalog.teme(id,utc+dt),frames);const double distance=(sat.position_m-xyz).norm();if(distance<best){best=distance;shift=dt;}}
        const auto delivered=temeToEcef(catalog.teme(id,utc+delay),frames);
        csv::write(anchors,{csv::number(t),id,csv::get(row,"decoded_satellite_id"),csv::get(row,"distance_m"),csv::number(shift),csv::number(best),csv::number(delay),csv::number((delivered.position_m-xyz).norm())});
    }
    ofstream consistency(out/"ira_channel3_frequency_consistency.csv");
    csv::write(consistency,{"ira_time_s","norad_id","demod_id","ira_available_s","ira_channel7_reference_offset_hz","ira_offset_scaled_to_channel3_hz","nearest_original_channel3_time_s","time_separation_s","channel3_reference_offset_hz","channel3_minus_scaled_ira_hz"});
    for(const auto& row:seeds)if(csv::get(row,"position_match_status")=="eligible_position_match"){
        const auto& packet=packets.at(csv::get(row,"demod_id"));const double t=n(row,"time_s"),utc=sdrutc::orbitSeconds(model.anchor_ns)+t;const string id=csv::get(row,"nearest_norad_id");
        const auto sat=temeToEcef(catalog.teme(id,utc),frames);
        const double ira_offset=n(packet,"frequency_hz")-Channel7NominalHz-predictDoppler(initial(reference,t),sat,Channel7NominalHz,0).frequency_hz;
        const double scaled=ira_offset*Channel3NominalHz/Channel7NominalHz;
        size_t nearest=observations.size();double distance=INFINITY;
        for(size_t i=0;i<observations.size();++i)if(observations[i].satellite_id==id&&abs(observations[i].time_s-t)<distance){nearest=i;distance=abs(observations[i].time_s-t);}
        const bool nearby=nearest<observations.size()&&distance<=2;
        csv::write(consistency,{csv::number(t),id,csv::get(row,"demod_id"),csv::get(row,"available_s"),csv::number(ira_offset),csv::number(scaled),nearby?csv::number(observations[nearest].time_s):"",nearby?csv::number(distance):"",nearby?csv::number(offsets[nearest]):"",nearby?csv::number(offsets[nearest]-scaled):""});
    }
}

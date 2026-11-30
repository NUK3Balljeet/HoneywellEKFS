// Calibration-only adapter. Reference position is never a navigation observation.
#pragma once
#include "TransmitterCalibration.h"
#include "DopplerModel.h"
#include <deque>
#include <set>
namespace leo {
struct KnownPositionTxPolicy {
    Vector3 reference_ecef_m=Vector3::Constant(Unset);
    double epsilon0=Unset,drift0=Unset;
    std::size_t minimum_points=30,minimum_satellites=2;
    double minimum_span_s=30,maximum_holdout_rms_hz=100,validity_s=600;
    double window_s=120,recent_s=30;
    std::size_t maximum_points_per_satellite=4096,maximum_satellites=128;
};
struct TxCalibrationPoint {double time_s,utc_s,carrier_hz,apparent_offset_hz;std::optional<uint64_t> first_sample,last_sample;};
struct TxCalibrationCheck {
    std::string norad_id,status;
    std::size_t training_points=0,holdout_points=0;
    double offset_hz=0,training_rms_hz=0,holdout_rms_hz=0,holdout_mean_hz=0,last_time_s=0;
    double train_start_s=0,train_end_s=0,holdout_start_s=0,holdout_end_s=0;
};
class KnownPositionTransmitterCalibration {
    KnownPositionTxPolicy policy_;
    std::map<std::string,std::deque<TxCalibrationPoint>> points_;
    std::set<std::string> seen_candidates_;
    std::deque<std::string> candidate_order_;
    std::optional<TransmitterCalibration> frozen_;
    double cutoff_s_=-1;
public:
    explicit KnownPositionTransmitterCalibration(KnownPositionTxPolicy policy):policy_(std::move(policy)){
        if(!policy_.reference_ecef_m.allFinite()||!std::isfinite(policy_.epsilon0)||!std::isfinite(policy_.drift0)||
           policy_.minimum_points<10||policy_.minimum_satellites<2||policy_.minimum_satellites>128||
           !std::isfinite(policy_.minimum_span_s)||policy_.minimum_span_s<=0||policy_.minimum_span_s>=policy_.window_s||
           !std::isfinite(policy_.maximum_holdout_rms_hz)||policy_.maximum_holdout_rms_hz<=0||
           !std::isfinite(policy_.validity_s)||policy_.validity_s<=0||policy_.validity_s>3600)
            throw std::invalid_argument("Invalid known-position TX calibration policy");
    }
    double receiverEpsilon(double time_s)const{return policy_.epsilon0+policy_.drift0*time_s;}
    bool frozen()const{return frozen_.has_value();}
    double cutoff()const{return cutoff_s_;}
    const TransmitterCalibration& table()const{if(!frozen_)throw std::logic_error("Calibration not frozen");return *frozen_;}
    const KnownPositionTxPolicy& policy()const{return policy_;}
    // Retain only unfinished tracks when the startup table freezes. This copy
    // still fits at the operator-declared reference, never the EKF position.
    KnownPositionTransmitterCalibration pendingAdditional()const{
        if(!frozen_)throw std::logic_error("Startup calibration has not frozen");
        auto pending=*this;pending.frozen_.reset();pending.cutoff_s_=-1;
        for(auto it=pending.points_.begin();it!=pending.points_.end();)
            if(frozen_->contains(it->first,it->second.back().carrier_hz))it=pending.points_.erase(it);else ++it;
        return pending;
    }
    double apparentOffset(const DopplerObservation& o)const{
        NavigationState reference;reference.position_ecef_m=policy_.reference_ecef_m;reference.velocity_ecef_m_s=Vector3::Zero();
        reference.fractional_frequency_bias=receiverEpsilon(o.time_s);
        return o.measured_doppler_hz-predictDoppler(reference,o.satellite,o.nominal_frequency_hz,0).frequency_hz;
    }
    bool observe(const DopplerObservation& o,const std::string& candidate){
        if(frozen_)throw std::logic_error("Cannot train transmitter corrections during navigation");
        if(candidate.empty()||!seen_candidates_.insert(candidate).second)return false;
        candidate_order_.push_back(candidate);if(candidate_order_.size()>524288){seen_candidates_.erase(candidate_order_.front());candidate_order_.pop_front();}
        if(!points_.count(o.satellite_id)&&points_.size()>=policy_.maximum_satellites)throw std::runtime_error("TX calibration satellite capacity exceeded");
        auto& p=points_[o.satellite_id];
        if(!p.empty()&&(o.time_s<=p.back().time_s||std::abs(o.nominal_frequency_hz-p.back().carrier_hz)>.001))
            return false;
        double b=apparentOffset(o);
        if(!std::isfinite(b)||!std::isfinite(o.utc_unix_s))throw std::invalid_argument("Non-finite calibration evidence");
        p.push_back({o.time_s,o.utc_unix_s,o.nominal_frequency_hz,b,
            o.sample_timing?std::optional<uint64_t>(o.sample_timing->interval.first):std::nullopt,
            o.sample_timing?std::optional<uint64_t>(o.sample_timing->interval.last()):std::nullopt});
        while(!p.empty()&&(p.size()>policy_.maximum_points_per_satellite||o.time_s-p.front().time_s>policy_.window_s))p.pop_front();
        return true;
    }
    std::vector<TxCalibrationCheck> checks(double now_s)const{
        std::vector<TxCalibrationCheck> result;
        for(const auto& [id,p]:points_){
            TxCalibrationCheck c;c.norad_id=id;c.last_time_s=p.back().time_s;c.status="WAITING_FOR_CALIBRATION_POINTS_AND_SPAN";
            if(p.size()<policy_.minimum_points||p.back().time_s-p.front().time_s<policy_.minimum_span_s){result.push_back(c);continue;}
            // Split by elapsed TIME, not sample count; dense bursts must not make
            // the chronological holdout arbitrarily short.
            double boundary=p.front().time_s+.7*(p.back().time_s-p.front().time_s);
            std::size_t train=0;while(train<p.size()&&p[train].time_s<=boundary)++train;
            std::optional<uint64_t> training_last_sample;
            for(std::size_t i=0;i<train;++i)if(p[i].last_sample)training_last_sample=training_last_sample?std::max(*training_last_sample,*p[i].last_sample):*p[i].last_sample;
            std::size_t holdout=train;
            while(holdout<p.size()&&(p[holdout].time_s<=p[train-1].time_s+.01||
                (p[holdout].first_sample&&training_last_sample&&*p[holdout].first_sample<=*training_last_sample)))++holdout;
            c.training_points=train;c.holdout_points=p.size()-holdout;
            if(train<10||c.holdout_points<10||p.back().time_s-p[holdout].time_s<5){c.status="WAITING_FOR_INDEPENDENT_LATER_HOLDOUT";result.push_back(c);continue;}
            c.train_start_s=p.front().time_s;c.train_end_s=p[train-1].time_s;c.holdout_start_s=p[holdout].time_s;c.holdout_end_s=p.back().time_s;
            for(std::size_t i=0;i<train;++i)c.offset_hz+=p[i].apparent_offset_hz;
            c.offset_hz/=train;
            for(std::size_t i=0;i<train;++i)c.training_rms_hz+=std::pow(p[i].apparent_offset_hz-c.offset_hz,2);
            c.training_rms_hz=std::sqrt(c.training_rms_hz/train);
            for(std::size_t i=holdout;i<p.size();++i){double e=p[i].apparent_offset_hz-c.offset_hz;c.holdout_mean_hz+=e;c.holdout_rms_hz+=e*e;}
            c.holdout_mean_hz/=c.holdout_points;c.holdout_rms_hz=std::sqrt(c.holdout_rms_hz/c.holdout_points);
            c.status=(c.training_rms_hz<=policy_.maximum_holdout_rms_hz&&c.holdout_rms_hz<=policy_.maximum_holdout_rms_hz)?"QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST":"REJECTED_NONCONSTANT_OR_NOISY_EFFECTIVE_OFFSET";
            if(now_s-p.back().time_s>policy_.recent_s)c.status="CALIBRATION_TRACK_NOT_RECENT";
            result.push_back(c);
        }return result;
    }
    bool tryFreeze(double now_s){
        if(frozen_)return true;
        auto c=checks(now_s);std::vector<TransmitterCalibrationEntry> entries;
        for(const auto& check:c)if(check.status=="QUALIFIED_EFFECTIVE_OFFSET_FOR_TEST"){
            const auto& last=points_.at(check.norad_id).back();TransmitterCalibrationEntry e;
            e.norad_id=check.norad_id;e.nominal_hz=last.carrier_hz;e.offset_hz=check.offset_hz;
            // This experiment treats the frozen coefficient as exact, explicitly.
            // Do not divide fit scatter by sqrt(N) and add that as independent
            // per-measurement noise: fixed-offset errors are correlated.
            e.independent_residual_std_hz=0;e.from_utc_s=last.utc_s;
            e.until_utc_s=last.utc_s+policy_.validity_s;e.calibration_id="KNOWN_POSITION_EFFECTIVE_OFFSET_NOT_ISOLATED_TX_BIAS";
            entries.push_back(e);
        }
        if(entries.size()<policy_.minimum_satellites)return false;
        frozen_=TransmitterCalibration::fixedForTest(entries);cutoff_s_=now_s;return true;
    }
};
}

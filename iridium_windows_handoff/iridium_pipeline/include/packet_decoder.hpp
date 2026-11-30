#pragma once
// Streaming C++ IQ -> burst detection -> synchronization -> DQPSK -> packet fields.
// RF core is a C++ port of iridium-sniffer; see radio/LICENSE and NOTICE.md.
#include "iq_reader.hpp"
#include "csv.hpp"
#include "message_decoder.hpp"
#include "radio/burst_detect.h"
#include "radio/burst_downmix.h"
#include "radio/qpsk_demod.h"
#include "radio/simd_kernels.h"
#include <filesystem>
#include <memory>
#include <functional>

using namespace std;
namespace fs=std::filesystem;


struct Decoder {
    // Optional live consumer: called only after the original IRA row is decoded.
    function<void(const csv::Row&)> on_ira;
    burst_downmix_t* downmix=nullptr;
    uint64_t sample_limit=0, bursts=0, frames=0, decoded_ira=0, decoded_ims=0;
    double sample_rate=0;
    ofstream raw, diagnostics, ira_json, ims_json, ira_csv, ims_csv;
    const vector<string> ira_header={"kind","time_ms","frequency_hz","snr_db","confidence_percent","amplitude","demod_id",
        "satellite_id","spot_beam_id","position_type","x_units_4km","y_units_4km","z_units_4km",
        "ecef_x_km","ecef_y_km","ecef_z_km","geocentric_latitude_deg","geodetic_latitude_deg","longitude_deg",
        "wgs84_model_altitude_km","toolkit_approx_altitude_km","radius_km","ring_alert_interval_units_90ms","ring_alert_interval_ms",
        "broadcast_time_slot_bit","epi_bit","broadcast_subband","bch_corrected_blocks","bch_corrected_bits","bch_complete",
        "fill_pairs","pages_complete","pages_terminated","pages","trailing_bits","decoded_data_bits","demod_bits",
        "time_s","burst_start_sample","burst_stop_sample","header_corrected_bits","parity_failed_blocks","header_parity_failures",
        "header_id_usable","review_status","position_type_basis","timestamp_basis","recording_end_truncated","nominal_channel7_offset_hz"};
    explicit Decoder(const fs::path& out) {
        raw.open(out/"demodulated.bits"); diagnostics.open(out/"all_demodulated_frames.csv");
        ira_json.open(out/"iridium_ira.jsonl"); ims_json.open(out/"iridium_messages.jsonl");
        ira_csv.open(out/"decoded_ira_review.csv"); ims_csv.open(out/"decoded_ims_review.csv");
        for (auto* stream:{&raw,&diagnostics,&ira_json,&ims_json,&ira_csv,&ims_csv}) {
            stream->imbue(locale::classic()); *stream<<setprecision(17);
            if (!*stream) throw runtime_error("Cannot create decoder output files.");
        }
        csv::write(ira_csv,ira_header);
        csv::write(ims_csv,{"kind","time_s","frequency_hz","demod_id","superframe_block","frame","group","declared_bch_pairs",
            "bch_complete","body_valid","format","ric","sequence","text","bcd","checksum10_valid","checksum7","acq_counter","message_complete"});
        csv::write(diagnostics,{"demod_id","time_s","frequency_hz","snr_db","confidence_percent","direction","access_code_ok",
            "packet_result","burst_start_sample","burst_stop_sample","frame_time_sample_x2","recording_end_truncated"});
    }
    ~Decoder() { if (downmix) burst_downmix_destroy(downmix); }
    static void callback(burst_data_t* burst,void* user) { static_cast<Decoder*>(user)->consume(burst); }
    void consume(burst_data_t* pointer) {
        unique_ptr<burst_data_t,void(*)(burst_data_t*)> holder(pointer,[](burst_data_t* b){free(b->samples);free(b);});
        auto& burst=*pointer;
        if (burst.info.start>=sample_limit) return; // drain padding is never a new observation
        ++bursts; burst.start_time_ns=0;
        downmix_frame_t* frame_pointer=nullptr;
        int count=burst_downmix_process(downmix,&burst,&frame_pointer);
        unique_ptr<downmix_frame_t,void(*)(downmix_frame_t*)> frame_holder(frame_pointer,[](downmix_frame_t* f){if(f){free(f->samples);free(f);}});
        if (!count) return;
        ++frames;
        demod_frame_t* decoded_pointer=nullptr;
        if (!qpsk_demod(frame_pointer,&decoded_pointer)) return;
        unique_ptr<demod_frame_t,void(*)(demod_frame_t*)> demod_holder(decoded_pointer,[](demod_frame_t* f){free(f->bits);free(f->llr);free(f);});
        const auto& demod=*decoded_pointer;
        const double time=demod.timestamp/1e9;
        if (time>=sample_limit/sample_rate) return;
        const bool truncated=burst.info.stop>sample_limit;
        ostringstream id; id<<"I:"<<setfill('0')<<setw(11)<<demod.id;
        Burst b; b.id=id.str(); b.timeMs=time*1000; b.frequencyHz=llround(demod.center_frequency);
        b.snrDb=demod.magnitude; b.confidence=demod.confidence; b.amplitude=demod.level;
        string raw_bits; raw_bits.reserve(demod.n_bits);
        for (int i=0;i<demod.n_bits;++i) raw_bits+=char('0'+demod.bits[i]);
        raw<<"RAW: recording-relative "<<b.timeMs<<' '<<b.frequencyHz<<" N:"<<b.snrDb<<showpos<<demod.noise<<noshowpos
           <<' '<<b.id<<' '<<b.confidence<<"% "<<b.amplitude<<' '<<demod.n_payload_symbols<<' '<<raw_bits<<'\n';
        b.bits=raw_bits; reverseSymbolBits(b.bits);
        const bool access=b.bits.size()>=120 && b.bits.compare(0,24,ACCESS_DOWN)==0;
        string result="ACCESS_CODE_OR_LENGTH_FAILED";
        if (access && b.bits.compare(24,32,MESSAGING_HEADER)==0) {
            Message message;
            if (decodeMessaging(b,message)) {
                ++decoded_ims;
                // Fragment text is exported, but complete-message integrity has
                // not been established by the decoder's checksum7 implementation.
                message.messageComplete=false;
                writeMessage(ims_json,message);
                csv::write(ims_csv,{message.kind,csv::number(time),to_string(b.frequencyHz),b.id,to_string(message.block),to_string(message.frame),
                    message.group,to_string(message.declaredPairs),to_string(message.completeBch),to_string(message.bodyValid),to_string(message.format),
                    to_string(message.ric),to_string(message.sequence),message.text,message.bcd,to_string(message.checksumValid),
                    to_string(message.checksum7),to_string(message.acquisitionCounter),"0"});
                result=message.completeBch?"IMS_BCH_COMPLETE":"IMS_PARTIAL_BCH";
            } else result="IMS_DECODE_FAILED";
        } else if (access) {
            IraFrame ra;
            if (decodeIra(b,ra)) {
                ++decoded_ira; writeIra(ira_json,ra);
                const bool usable=ra.headerParityFailures==0 && !truncated;
                string status=usable?"HEADER_BCH_PARITY_OK":"REVIEW_HEADER_PARITY_OR_END";
                if (!ra.bchComplete) status+="|PARTIAL_BCH";
                if (ra.parityFailures) status+="|PARITY_FAILURE";
                if (!ra.pageListComplete) status+="|INCOMPLETE_PAGES";
                csv::Row row;
                auto put=[&](const string& key,double value){row[key]=csv::number(value);};
                row["kind"]="IRA";put("time_ms",b.timeMs);put("frequency_hz",b.frequencyHz);put("snr_db",b.snrDb);
                put("confidence_percent",b.confidence);put("amplitude",b.amplitude);row["demod_id"]=b.id;
                put("satellite_id",ra.sat);put("spot_beam_id",ra.beam);row["position_type"]=ra.positionType;
                put("x_units_4km",ra.x);put("y_units_4km",ra.y);put("z_units_4km",ra.z);
                put("ecef_x_km",ra.ecefXKm);put("ecef_y_km",ra.ecefYKm);put("ecef_z_km",ra.ecefZKm);
                put("geocentric_latitude_deg",ra.latitudeGeocentricDeg);put("geodetic_latitude_deg",ra.latitudeGeodeticDeg);
                put("longitude_deg",ra.longitudeDeg);put("wgs84_model_altitude_km",ra.altitudeGeodeticKm);
                put("toolkit_approx_altitude_km",ra.toolkitAltitudeKm);put("radius_km",ra.radiusKm);
                put("ring_alert_interval_units_90ms",ra.interval);put("ring_alert_interval_ms",ra.interval*90);
                put("broadcast_time_slot_bit",ra.broadcastTimeSlot);put("epi_bit",ra.epi);put("broadcast_subband",ra.broadcastSubband);
                put("bch_corrected_blocks",ra.correctedBlocks);put("bch_corrected_bits",ra.correctedBits);put("bch_complete",ra.bchComplete);
                put("fill_pairs",ra.fillPairs);put("pages_complete",ra.pageListComplete);put("pages_terminated",ra.pageTerminated);
                ostringstream pages; pages<<'[';
                for (size_t i=0;i<ra.pages.size();++i) {
                    const auto& page=ra.pages[i]; if(i)pages<<',';
                    ostringstream tmsi;tmsi<<hex<<setw(8)<<setfill('0')<<page.tmsi;
                    pages<<"{\"tmsi_hex\":"<<jsonEscape(tmsi.str())<<",\"msc_id\":"<<page.mscId
                         <<",\"reserved1\":"<<page.zero1<<",\"reserved2\":"<<page.zero2<<",\"raw_bits\":"<<jsonEscape(page.rawBits)<<'}';
                }
                pages<<']';row["pages"]=pages.str();put("trailing_bits",ra.trailingBits);
                row["decoded_data_bits"]=ra.decodedBits;row["demod_bits"]=b.bits;put("time_s",time);
                row["burst_start_sample"]=to_string(burst.info.start);row["burst_stop_sample"]=to_string(min(burst.info.stop,sample_limit));
                put("header_corrected_bits",ra.headerCorrectedBits);put("parity_failed_blocks",ra.parityFailures);put("header_parity_failures",ra.headerParityFailures);
                put("header_id_usable",usable);row["review_status"]=status;row["position_type_basis"]="WGS84_HEIGHT_HEURISTIC";
                row["timestamp_basis"]="CORRELATED_UNIQUE_WORD";put("recording_end_truncated",truncated);
                put("nominal_channel7_offset_hz",b.frequencyHz-(1626000000.0+13*(500000.0/24.0)));
                csv::write(ira_csv,ira_header,row);result="IRA_"+status; if(on_ira)on_ira(row);
            } else result="UNSUPPORTED_TYPE_OR_IRA_DECODE_FAILED";
        }
        csv::write(diagnostics,{b.id,csv::number(time),csv::number(demod.center_frequency),csv::number(b.snrDb),to_string(b.confidence),
            demod.direction==DIR_DOWNLINK?"DL":"UL",to_string(access),result,to_string(burst.info.start),
            to_string(min(burst.info.stop,sample_limit)),to_string(llround(2*time*sample_rate)),to_string(truncated)});
    }
    void finish() {
        for (auto* stream:{&raw,&diagnostics,&ira_json,&ims_json,&ira_csv,&ims_csv}) {
            stream->flush(); if(!*stream)throw runtime_error("Decoder output write failed.");
        }
    }
};


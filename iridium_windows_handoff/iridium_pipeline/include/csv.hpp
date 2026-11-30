#pragma once
// Small CSV reader/writer: quoted commas, quotes and empty fields are supported.
#include <fstream>
#include <iomanip>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
namespace csv {
using namespace std;
inline string quote(const string& value) {
    if (value.find_first_of(",\"\r\n") == string::npos) return value;
    string result = "\"";
    for (char c : value) { if (c == '"') result += '"'; result += c; }
    return result + '"';
}
inline vector<string> split(const string& line) {
    vector<string> result; string field; bool quoted=false;
    for (size_t i=0; i<line.size(); ++i) {
        char c=line[i];
        if (c=='"') {
            if (quoted && i+1<line.size() && line[i+1]=='"') { field+='"'; ++i; }
            else quoted=!quoted;
        } else if (c==',' && !quoted) { result.push_back(field); field.clear(); }
        else if (c!='\r') field+=c;
    }
    if (quoted) throw runtime_error("Unterminated CSV field.");
    result.push_back(field); return result;
}
using Row=map<string,string>;
inline vector<Row> read(const string& path) {
    ifstream in(path); if (!in) throw runtime_error("Cannot read "+path);
    string line; if (!getline(in,line)) throw runtime_error("Missing CSV header: "+path);
    auto header=split(line); vector<Row> rows;
    while (getline(in,line)) {
        if (line.empty()) continue;
        auto fields=split(line);
        if (fields.size()!=header.size()) throw runtime_error("CSV width mismatch: "+path);
        Row row; for (size_t i=0;i<header.size();++i) row[header[i]]=fields[i];
        rows.push_back(move(row));
    }
    if (in.bad()) throw runtime_error("CSV read failed: "+path);
    return rows;
}
inline string number(double value) { ostringstream out; out<<setprecision(17)<<value; return out.str(); }
inline string get(const Row& row,const string& key) { auto it=row.find(key); return it==row.end()?"":it->second; }
inline double numeric(const Row& row,const string& key) { return stod(get(row,key)); }
inline void write(ostream& out,const vector<string>& fields) {
    for (size_t i=0;i<fields.size();++i) { if (i) out<<','; out<<quote(fields[i]); } out<<'\n';
    if (!out) throw runtime_error("CSV output write failed.");
}
inline void write(ostream& out,const vector<string>& header,const Row& row) {
    vector<string> fields; for (const auto& name:header) fields.push_back(get(row,name)); write(out,fields);
}
}

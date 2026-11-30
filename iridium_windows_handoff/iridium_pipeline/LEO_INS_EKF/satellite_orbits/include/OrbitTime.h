#pragma once
#include <string>
namespace leo::orbits {
bool leapYear(int year);
bool validDate(int year,int month,int day);
double calendarUtc(int year,int month,int day,int hour=0,int minute=0,double second=0);
// Observations require explicit Z/+00:00. CelesTrak OMM epochs may omit Z.
double parseUtc(const std::string& value,bool allow_implicit_utc=false);
std::string formatUtc(double unix_s);
}

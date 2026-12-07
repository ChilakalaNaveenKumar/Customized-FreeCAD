// SPDX-License-Identifier: LGPL-2.1-or-later

#ifndef MEASURE_MEASURETYPEIDS_H
#define MEASURE_MEASURETYPEIDS_H

namespace Measure::TypeIds
{

// Identifiers of the measure types registered with App::MeasureManager.
inline constexpr const char* distance = "DISTANCE";
inline constexpr const char* distanceFree = "DISTANCEFREE";
inline constexpr const char* angle = "ANGLE";
inline constexpr const char* length = "LENGTH";
inline constexpr const char* position = "POSITION";
inline constexpr const char* area = "AREA";
inline constexpr const char* diameter = "DIAMETER";
inline constexpr const char* radius = "RADIUS";
inline constexpr const char* centerOfMass = "CENTEROFMASS";

}  // namespace Measure::TypeIds

#endif  // MEASURE_MEASURETYPEIDS_H

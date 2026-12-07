// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2022 Abdullah Tahiri <abdullah.tahiri.yo@gmail.com>     *
 *                                                                         *
 *   This file is part of the FreeCAD CAx development system.              *
 *                                                                         *
 *   This library is free software; you can redistribute it and/or         *
 *   modify it under the terms of the GNU Library General Public           *
 *   License as published by the Free Software Foundation; either          *
 *   version 2 of the License, or (at your option) any later version.      *
 *                                                                         *
 *   This library  is distributed in the hope that it will be useful,      *
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of        *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the         *
 *   GNU Library General Public License for more details.                  *
 *                                                                         *
 *   You should have received a copy of the GNU Library General Public     *
 *   License along with this library; see the file COPYING.LIB. If not,    *
 *   write to the Free Software Foundation, Inc., 59 Temple Place,         *
 *   Suite 330, Boston, MA  02111-1307, USA                                *
 *                                                                         *
 ***************************************************************************/

#include <algorithm>
#include <array>
#include <cctype>
#include <format>
#include <map>
#include <regex>
#include <string_view>
#include <boost/algorithm/string/regex.hpp>
#include <boost/format.hpp>

#include <App/Expression.h>
#include <App/ObjectIdentifier.h>
#include <Base/Console.h>
#include <Base/Exception.h>
#include <Mod/Sketcher/App/Constraint.h>
#include <Mod/Sketcher/App/GeometryFacade.h>
#include <Mod/Sketcher/App/SketchObject.h>

#include "PythonConverter.h"


using namespace Sketcher;

namespace
{
bool hasInternalGeometry(const Part::Geometry* geo)
{
    return geo->is<Part::GeomEllipse>() || geo->is<Part::GeomArcOfEllipse>()
        || geo->is<Part::GeomArcOfHyperbola>() || geo->is<Part::GeomArcOfParabola>()
        || geo->is<Part::GeomBSplineCurve>();
}

std::string escapeForPython(const std::string& input)
{
    std::string result;
    result.reserve(input.length());
    for (char c : input) {
        if (c == '\\') {
            result += "\\\\";
        }
        else if (c == '\'') {
            result += "\\'";
        }
        else {
            result += c;
        }
    }
    return result;
}
}  // namespace

std::string PythonConverter::convert(const Part::Geometry* geo, Mode mode)
{
    // "addGeometry(Part.LineSegment(App.Vector(%.8f,%.8f,0),App.Vector(%.8f,%.8f,0)),%s)"

    std::string command;
    auto sg = process(geo);

    command = boost::str(
        boost::format("addGeometry(%s,%s)\n") % sg.creation % (sg.construction ? "True" : "False")
    );

    if (hasInternalGeometry(geo) && mode == Mode::CreateInternalGeometry) {
        command += "ActiveSketch.exposeInternalGeometry(len(ActiveSketch.Geometry) - 1)\n";
    }

    return command;
}

std::string PythonConverter::convert(const Sketcher::Constraint* constraint, GeoIdMode geoIdMode)
{
    // addConstraint(Sketcher.Constraint('Distance',%d,%.8f))
    std::string command;
    auto cg = process(constraint, geoIdMode);

    command = boost::str(boost::format("addConstraint(%s)\n") % cg);

    return command;
}

std::string PythonConverter::convert(
    const std::string& doc,
    const std::vector<Part::Geometry*>& geos,
    Mode mode
)
{
    if (geos.empty()) {
        return std::string();
    }

    // Generates a list for consecutive geometries of construction type, or of normal type
    auto printGeoList = [&doc](const std::string& geolist, int ngeos, bool construction) {
        std::string command;

        if (ngeos > 0) {
            if (construction) {
                command = boost::str(
                    boost::format(
                        "constrGeoList = []\n%s%s.addGeometry(constrGeoList,%s)\n"
                        "del constrGeoList\n"
                    )
                    % geolist % doc % "True"
                );
            }
            else {
                command = boost::str(
                    boost::format("geoList = []\n%s%s.addGeometry(geoList,%s)\ndel geoList\n")
                    % geolist % doc % "False"
                );
            }
        }

        return command;
    };

    std::string command = boost::str(boost::format("lastGeoId = len(ActiveSketch.Geometry)\n"));

    // Adds a list of consecutive geometries of a same construction type to the generating command
    auto addToCommands = [&command,
                          &printGeoList](const std::string& geolist, int ngeos, bool construction) {
        auto newcommand = printGeoList(geolist, ngeos, construction);

        if (command.empty()) {
            command = std::move(newcommand);
        }
        else {
            command += "\n";
            command += newcommand;
        }
    };

    std::string geolist;
    int ngeos = 0;
    bool currentconstruction = Sketcher::GeometryFacade::getConstruction(geos[0]);

    for (auto geo : geos) {
        auto sg = process(geo);

        if (sg.construction != currentconstruction) {
            // if it switches from construction to normal or vice versa, flush elements so far in
            // order to keep order of creation
            addToCommands(geolist, ngeos, currentconstruction);

            geolist.clear();
            ngeos = 0;
            currentconstruction = sg.construction;
        }

        if (sg.construction) {
            geolist = boost::str(boost::format("%sconstrGeoList.append(%s)\n") % geolist % sg.creation);
        }
        else {
            geolist = boost::str(boost::format("%sgeoList.append(%s)\n") % geolist % sg.creation);
        }

        ngeos++;
    }

    addToCommands(geolist, ngeos, currentconstruction);

    int index = 0;
    if (mode == Mode::CreateInternalGeometry) {
        for (auto geo : geos) {
            if (hasInternalGeometry(geo)) {
                command += boost::str(
                    boost::format("%s.exposeInternalGeometry(lastGeoId + %d)\n") % doc % index
                );
            }
            index++;
        }
    }

    return command;
}

std::string PythonConverter::convert(
    const std::string& doc,
    const std::vector<Sketcher::Constraint*>& constraints,
    GeoIdMode geoIdMode
)
{
    // names are only carried when pasting into a sketch (lastConstraintId is the first new id)
    const bool carryNames = geoIdMode == GeoIdMode::AddLastGeoIdToGeoIds;
    auto nameStatements = [&]() {
        std::string statements;
        for (size_t i = 0; carryNames && i < constraints.size(); ++i) {
            if (!constraints[i]->Name.empty()) {
                statements += boost::str(
                    boost::format("%s.renameConstraint(lastConstraintId + %d, '%s')\n") % doc % i
                    % escapeForPython(constraints[i]->Name)
                );
            }
        }
        return statements;
    };
    const std::string idStatement = carryNames
        ? "lastConstraintId = len(ActiveSketch.Constraints)\n"
        : "";

    if (constraints.size() == 1) {
        auto cg = convert(constraints[0], geoIdMode);

        return idStatement + boost::str(boost::format("%s.%s\n") % doc % cg) + nameStatements();
    }

    std::string constraintlist = "constraintList = []";

    for (auto constraint : constraints) {
        auto cg = process(constraint, geoIdMode);

        constraintlist = boost::str(
            boost::format("%s\nconstraintList.append(%s)") % constraintlist % cg
        );
    }

    if (!constraints.empty()) {
        constraintlist = boost::str(
            boost::format("%s\n%s.addConstraint(constraintList)\ndel constraintList\n")
            % constraintlist % doc
        );
        constraintlist = idStatement + constraintlist + nameStatements();
    }

    return constraintlist;
}

std::string PythonConverter::convertConstraintExpressions(
    const std::string& doc,
    const Sketcher::SketchObject* sketch,
    const std::vector<int>& constraintIds
)
{
    std::set<std::string> copiedNames;
    for (int id : constraintIds) {
        const auto& name = sketch->Constraints[id]->Name;
        if (!name.empty()) {
            copiedNames.insert(name);
        }
    }

    std::string statements;
    for (int id : constraintIds) {
        const auto& name = sketch->Constraints[id]->Name;
        if (name.empty()) {
            continue;
        }
        auto path = sketch->Constraints.createPath(id);
        auto info = sketch->getExpression(path);
        if (!info.expression) {
            continue;
        }

        bool insideCopy = true;
        for (const auto& [ident, hidden] : info.expression->getIdentifiers()) {
            (void)hidden;
            // only simple references to a copied named constraint of this sketch are kept
            if (ident.getDocumentObject() != sketch || ident.getPropertyName() != "Constraints"
                || ident.numSubComponents() != 2 || !ident.getPropertyComponent(1).isSimple()
                || !copiedNames.contains(ident.getPropertyComponent(1).getName())) {
                insideCopy = false;
                break;
            }
        }
        if (!insideCopy) {
            Base::Console().message(
                "Sketcher: the expression of constraint '{}' refers to elements that are not "
                "copied "
                "and is not copied\n",
                name
            );
            continue;
        }

        std::string text = info.expression->toString();
        // relative form: the pasted expression must refer to the sketch it is pasted in
        for (const std::string& own :
             {std::string(sketch->getNameInDocument()) + ".Constraints.",
              "<<" + std::string(sketch->Label.getValue()) + ">>.Constraints."}) {
            size_t pos = 0;
            while ((pos = text.find(own, pos)) != std::string::npos) {
                text.replace(pos, own.size(), ".Constraints.");
                pos += std::string(".Constraints.").size();
            }
        }
        statements += boost::str(
            boost::format("%s.setExpression('.Constraints.%s', '%s')\n") % doc
            % escapeForPython(name) % escapeForPython(text)
        );
    }
    return statements;
}

std::string PythonConverter::makeConstraintNamesUnique(
    const std::string& script,
    const std::set<std::string>& existingNames
)
{
    static const std::regex renameLine(
        R"(^objectStr\.renameConstraint\(lastConstraintId \+ \d+, '((?:[^'\\]|\\.)*)'\)$)"
    );

    std::set<std::string> taken = existingNames;
    std::map<std::string, std::string> renamed;
    size_t pos = 0;
    while (pos < script.size()) {
        size_t end = script.find('\n', pos);
        if (end == std::string::npos) {
            end = script.size();
        }
        std::string line = script.substr(pos, end - pos);
        std::smatch match;
        if (std::regex_match(line, match, renameLine)) {
            const std::string name = match[1];
            std::string unique = name;
            for (int k = 1; taken.contains(unique); ++k) {
                unique = name + "_" + std::to_string(k);
            }
            taken.insert(unique);
            if (unique != name) {
                renamed[name] = unique;
            }
        }
        pos = end + 1;
    }
    if (renamed.empty()) {
        return script;
    }

    std::string result;
    pos = 0;
    while (pos < script.size()) {
        size_t end = script.find('\n', pos);
        std::string line = script.substr(pos, end == std::string::npos ? end : end - pos);
        std::smatch match;
        if (line.starts_with("objectStr.renameConstraint(")
            || line.starts_with("objectStr.setExpression(")) {
            for (const auto& [from, to] : renamed) {
                if (line.starts_with("objectStr.renameConstraint(")) {
                    std::string quoted = "'" + from + "')";
                    if (line.ends_with(quoted)) {
                        line = line.substr(0, line.size() - quoted.size()) + "'" + to + "')";
                    }
                }
                else {
                    std::regex ref(
                        "\\.Constraints\\."
                        + std::regex_replace(from, std::regex(R"([.^$|()\[\]{}*+?\\])"), R"(\$&)")
                        + R"((?![A-Za-z0-9_]))"
                    );
                    line = std::regex_replace(line, ref, ".Constraints." + to);
                }
            }
        }
        result += line;
        if (end == std::string::npos) {
            break;
        }
        result += '\n';
        pos = end + 1;
    }
    return result;
}

template<typename T>
std::string makeSplineInfoArrayString(const std::vector<T>& rInfoVec)
{
    std::stringstream stream;
    if constexpr (std::is_same_v<T, Base::Vector3d>) {
        for (const auto& rInfo : rInfoVec) {
            stream << "App.Vector(" << boost::str(boost::format("%.8f") % rInfo.x) << ", "
                   << boost::str(boost::format("%.8f") % rInfo.y) << "), ";
        }
    }
    else {
        for (const auto& rInfo : rInfoVec) {
            stream << boost::str(boost::format("%.8f") % rInfo) << ", ";
        }
    }

    std::string res = stream.str();
    // remove last comma and add brackets
    int index = res.rfind(',');
    res.resize(index);
    return std::format("[{}]", res);
    ;
}

PythonConverter::SingleGeometry PythonConverter::process(const Part::Geometry* geo)
{
    static std::map<const Base::Type, std::function<SingleGeometry(const Part::Geometry* geo)>> converterMap = {
        {Part::GeomLineSegment::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto sgeo = static_cast<const Part::GeomLineSegment*>(geo);
             SingleGeometry sg;
             sg.creation = boost::str(
                 boost::format(
                     "Part.LineSegment(App.Vector(%.8f, %.8f, %.8f),App.Vector(%.8f, %.8f, %.8f))"
                 )
                 % sgeo->getStartPoint().x % sgeo->getStartPoint().y % sgeo->getStartPoint().z
                 % sgeo->getEndPoint().x % sgeo->getEndPoint().y % sgeo->getEndPoint().z
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomArcOfCircle::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto arc = static_cast<const Part::GeomArcOfCircle*>(geo);
             double startAngle, endAngle;
             arc->getRange(startAngle, endAngle, /*emulateCCWXY=*/true);
             SingleGeometry sg;
             sg.creation = boost::str(
                 boost::format(
                     "Part.ArcOfCircle(Part.Circle(App.Vector(%.8f, %.8f, "
                     "%.8f), App.Vector(%.8f, %.8f, %.8f), %.8f), %.8f, %.8f)"
                 )
                 % arc->getCenter().x % arc->getCenter().y % arc->getCenter().z
                 % arc->getAxisDirection().x % arc->getAxisDirection().y % arc->getAxisDirection().z
                 % arc->getRadius() % startAngle % endAngle
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomPoint::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto sgeo = static_cast<const Part::GeomPoint*>(geo);
             SingleGeometry sg;
             sg.creation = boost::str(
                 boost::format("Part.Point(App.Vector(%.8f, %.8f, %.8f))") % sgeo->getPoint().x
                 % sgeo->getPoint().y % sgeo->getPoint().z
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomEllipse::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto ellipse = static_cast<const Part::GeomEllipse*>(geo);
             SingleGeometry sg;
             auto center = ellipse->getCenter();
             auto periapsis = center + ellipse->getMajorAxisDir() * ellipse->getMajorRadius();
             auto positiveB = center + ellipse->getMinorAxisDir() * ellipse->getMinorRadius();
             sg.creation = boost::str(
                 boost::format(
                     "Part.Ellipse(App.Vector(%.8f, %.8f, %.8f), App.Vector(%.8f, "
                     "%.8f, %.8f), App.Vector(%.8f, %.8f, %.8f))"
                 )
                 % periapsis.x % periapsis.y % periapsis.z % positiveB.x % positiveB.y % positiveB.z
                 % center.x % center.y % center.z
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomArcOfEllipse::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto aoe = static_cast<const Part::GeomArcOfEllipse*>(geo);
             double startAngle, endAngle;
             aoe->getRange(startAngle, endAngle, /*emulateCCWXY=*/true);
             SingleGeometry sg;
             auto center = aoe->getCenter();
             auto periapsis = center + aoe->getMajorAxisDir() * aoe->getMajorRadius();
             auto positiveB = center + aoe->getMinorAxisDir() * aoe->getMinorRadius();
             sg.creation = boost::str(
                 boost::format(
                     "Part.ArcOfEllipse(Part.Ellipse(App.Vector(%.8f, %.8f, %.8f), "
                     "App.Vector(%.8f, "
                     "%.8f, %.8f), App.Vector(%.8f, %.8f, %.8f)), %.8f, %.8f)"
                 )
                 % periapsis.x % periapsis.y % periapsis.z % positiveB.x % positiveB.y % positiveB.z
                 % center.x % center.y % center.z % startAngle % endAngle
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomArcOfHyperbola::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto aoh = static_cast<const Part::GeomArcOfHyperbola*>(geo);
             double startAngle, endAngle;
             aoh->getRange(startAngle, endAngle, /*emulateCCWXY=*/true);
             SingleGeometry sg;
             auto center = aoh->getCenter();
             auto majAxisPoint = center + aoh->getMajorAxisDir() * aoh->getMajorRadius();
             auto minAxisPoint = center + aoh->getMinorAxisDir() * aoh->getMinorRadius();
             sg.creation = boost::str(
                 boost::format(
                     "Part.ArcOfHyperbola(Part.Hyperbola(App.Vector(%.8f, %.8f, %.8f), "
                     "App.Vector(%.8f, %.8f, %.8f), App.Vector(%.8f, %.8f, %.8f)), %.8f, "
                     "%.8f)"
                 )
                 % majAxisPoint.x % majAxisPoint.y % majAxisPoint.z % minAxisPoint.x % minAxisPoint.y
                 % minAxisPoint.z % center.x % center.y % center.z % startAngle % endAngle
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomArcOfParabola::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto aop = static_cast<const Part::GeomArcOfParabola*>(geo);
             double startAngle, endAngle;
             aop->getRange(startAngle, endAngle, /*emulateCCWXY=*/true);
             SingleGeometry sg;
             auto focus = aop->getFocus();
             auto axisPoint = aop->getCenter();
             sg.creation = boost::str(
                 boost::format(
                     "Part.ArcOfParabola(Part.Parabola(App.Vector(%.8f, %.8f, %.8f), "
                     "App.Vector(%.8f, %.8f, %.8f), App.Vector(0, 0, 1)), %.8f, %.8f)"
                 )
                 % focus.x % focus.y % focus.z % axisPoint.x % axisPoint.y % axisPoint.z
                 % startAngle % endAngle
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomBSplineCurve::getClassTypeId(),
         [](const Part::Geometry* geo) {
             auto bSpline = static_cast<const Part::GeomBSplineCurve*>(geo);

             std::string controlpoints = makeSplineInfoArrayString(bSpline->getPoles());
             std::string mults = makeSplineInfoArrayString(bSpline->getMultiplicities());
             std::string knots = makeSplineInfoArrayString(bSpline->getKnots());
             std::string weights = makeSplineInfoArrayString(bSpline->getWeights());

             SingleGeometry sg;
             sg.creation = boost::str(
                 boost::format("Part.BSplineCurve(%s, %s, %s, %s, %d, %s, False)")
                 % controlpoints.c_str() % mults.c_str() % knots.c_str()
                 % (bSpline->isPeriodic() ? "True" : "False") % bSpline->getDegree() % weights.c_str()
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
        {Part::GeomCircle::getClassTypeId(), [](const Part::Geometry* geo) {
             auto circle = static_cast<const Part::GeomCircle*>(geo);
             SingleGeometry sg;
             sg.creation = boost::str(
                 boost::format(
                     "Part.Circle(App.Vector(%.8f, %.8f, %.8f), App.Vector(%.8f, %.8f, %.8f), %.8f)"
                 )
                 % circle->getCenter().x % circle->getCenter().y % circle->getCenter().z
                 % circle->getAxisDirection().x % circle->getAxisDirection().y
                 % circle->getAxisDirection().z % circle->getRadius()
             );
             sg.construction = Sketcher::GeometryFacade::getConstruction(geo);
             return sg;
         }},
    };

    auto result = converterMap.find(geo->getTypeId());

    if (result == converterMap.end()) {
        THROWM(Base::ValueError, "PythonConverter: Geometry Type not supported")
    }

    auto creator = result->second;

    return creator(geo);
}

std::string PythonConverter::process(const Sketcher::Constraint* constraint, GeoIdMode geoIdMode)
{
    // Helper to format geometry IDs for Python (handles 'lastGeoId + X' logic)
    auto formatGeoId = [&](int geoId) {
        if (geoId >= 0 && geoIdMode == GeoIdMode::AddLastGeoIdToGeoIds) {
            return "lastGeoId + " + std::to_string(geoId);
        }
        return std::to_string(geoId);
    };

    // Pre-format elements and positions as strings
    std::string id1 = formatGeoId(constraint->First);
    std::string id2 = formatGeoId(constraint->Second);
    std::string id3 = formatGeoId(constraint->Third);

    std::string pos1 = std::to_string(static_cast<int>(constraint->FirstPos));
    std::string pos2 = std::to_string(static_cast<int>(constraint->SecondPos));
    std::string pos3 = std::to_string(static_cast<int>(constraint->ThirdPos));

    std::string id1pos1 = id1 + ", " + pos1;
    std::string id2pos2 = id2 + ", " + pos2;

    std::string val = std::to_string(constraint->getValue());

    // Booleans to simplify the logic branches
    bool secondUndef = (constraint->Second == GeoEnum::GeoUndef);
    bool thirdUndef = (constraint->Third == GeoEnum::GeoUndef);
    bool firstIsEdge = (constraint->FirstPos == Sketcher::PointPos::none);
    bool secondIsEdge = (constraint->SecondPos == Sketcher::PointPos::none);
    bool thirdIsEdge = (constraint->ThirdPos == Sketcher::PointPos::none);

    std::string res;

    switch (constraint->Type) {
        case Sketcher::Coincident:
            res = "Coincident', " + id1pos1 + ", " + id2pos2;
            break;
        case Sketcher::Horizontal:
            if (secondUndef) {
                res = "Horizontal', " + id1;
            }
            else {
                res = "Horizontal', " + id1pos1 + ", " + id2pos2;
            }
            break;
        case Sketcher::Vertical:
            if (secondUndef) {
                res = "Vertical', " + id1;
            }
            else {
                res = "Vertical', " + id1pos1 + ", " + id2pos2;
            }
            break;
        case Sketcher::Block:
            res = "Block', " + id1;
            break;
        case Sketcher::Tangent:
            if (firstIsEdge) {
                res = "Tangent', " + id1 + ", " + id2;
            }
            else if (secondIsEdge) {
                res = "Tangent', " + id1pos1 + ", " + id2;
            }
            else {
                res = "Tangent', " + id1pos1 + ", " + id2pos2;
            }
            break;
        case Sketcher::Parallel:
            res = "Parallel', " + id1 + ", " + id2;
            break;
        case Sketcher::Perpendicular:
            if (firstIsEdge) {
                res = "Perpendicular', " + id1 + ", " + id2;
            }
            else if (secondIsEdge) {
                res = "Perpendicular', " + id1pos1 + ", " + id2;
            }
            else {
                res = "Perpendicular', " + id1pos1 + ", " + id2pos2;
            }
            break;
        case Sketcher::Equal:
            res = "Equal', " + id1 + ", " + id2;
            break;
        case Sketcher::Distance:
            if (secondUndef) {
                res = "Distance', " + id1 + ", " + val;
            }
            else if (firstIsEdge) {
                res = "Distance', " + id1 + ", " + id2 + ", " + val;
            }
            else if (secondIsEdge) {
                res = "Distance', " + id1pos1 + ", " + id2 + ", " + val;
            }
            else {
                res = "Distance', " + id1pos1 + ", " + id2pos2 + ", " + val;
            }
            break;
        case Sketcher::Angle:
            if (secondUndef) {
                res = "Angle', " + id1 + ", " + val;
            }
            else if (thirdUndef) {
                if (secondIsEdge) {
                    res = "Angle', " + id1 + ", " + id2 + ", " + val;
                }
                else {
                    res = "Angle', " + id1pos1 + ", " + id2pos2 + ", " + val;
                }
            }
            else {
                res = "AngleViaPoint', " + id1 + ", " + id2 + ", " + id3 + ", " + pos3 + ", " + val;
            }
            break;
        case Sketcher::DistanceX:
            if (firstIsEdge && secondUndef) {
                res = "DistanceX', " + id1 + ", " + val;
            }
            else if (secondIsEdge) {
                res = "DistanceX', " + id1pos1 + ", " + val;
            }
            else {
                res = "DistanceX', " + id1pos1 + ", " + id2pos2 + ", " + val;
            }
            break;
        case Sketcher::DistanceY:
            if (firstIsEdge && secondUndef) {
                res = "DistanceY', " + id1 + ", " + val;
            }
            else if (secondIsEdge) {
                res = "DistanceY', " + id1pos1 + ", " + val;
            }
            else {
                res = "DistanceY', " + id1pos1 + ", " + id2pos2 + ", " + val;
            }
            break;
        case Sketcher::Radius:
            res = "Radius', " + id1 + ", " + val;
            break;
        case Sketcher::Diameter:
            res = "Diameter', " + id1 + ", " + val;
            break;
        case Sketcher::Weight:
            res = "Weight', " + id1 + ", " + val;
            break;
        case Sketcher::PointOnObject:
            res = "PointOnObject', " + id1pos1 + ", " + id2;
            break;
        case Sketcher::Symmetric:
            if (thirdIsEdge) {
                res = "Symmetric', " + id1pos1 + ", " + id2pos2 + ", " + id3;
            }
            else {
                res = "Symmetric', " + id1pos1 + ", " + id2pos2 + ", " + id3 + ", " + pos3;
            }
            break;
        case Sketcher::SnellsLaw:
            res = "SnellsLaw', " + id1pos1 + ", " + id2pos2 + ", " + id3 + ", " + val;
            break;
        case Sketcher::InternalAlignment: {
            std::string alignType = constraint->internalAlignmentTypeToString();
            if (constraint->AlignmentType == EllipseMajorDiameter
                || constraint->AlignmentType == EllipseMinorDiameter
                || constraint->AlignmentType == HyperbolaMajor
                || constraint->AlignmentType == HyperbolaMinor
                || constraint->AlignmentType == ParabolaFocalAxis) {
                res = "InternalAlignment:" + alignType + "', " + id1 + ", " + id2;
            }
            else if (
                constraint->AlignmentType == EllipseFocus1 || constraint->AlignmentType == EllipseFocus2
                || constraint->AlignmentType == HyperbolaFocus
                || constraint->AlignmentType == ParabolaFocus
            ) {
                res = "InternalAlignment:" + alignType + "', " + id1pos1 + ", " + id2;
            }
            else if (constraint->AlignmentType == BSplineControlPoint) {
                res = "InternalAlignment:" + alignType + "', " + id1pos1 + ", " + id2 + ", "
                    + std::to_string(constraint->InternalAlignmentIndex);
            }
            else if (constraint->AlignmentType == BSplineKnotPoint) {
                res = "InternalAlignment:" + alignType + "', " + id1 + ", 1, " + id2 + ", "
                    + std::to_string(constraint->InternalAlignmentIndex);
            }
            else {
                THROWM(Base::ValueError, "PythonConverter: Constraint Alignment Type not supported")
            }
            break;
        }
        case Sketcher::Group:
        case Sketcher::Text: {
            std::string list = "[";
            for (int i = 0; constraint->hasElement(i); ++i) {
                if (i > 0) {
                    list += ", ";
                }
                list += formatGeoId(constraint->getGeoId(i)) + ", "
                    + std::to_string(constraint->getPosIdAsInt(i));
            }
            list += "]";

            if (constraint->Type == Sketcher::Group) {
                res = "Group', " + list;
            }
            else {
                res = "Text', " + list + ", '" + escapeForPython(constraint->getText()) + "', '"
                    + escapeForPython(constraint->getFont()) + "', "
                    + (constraint->getIsTextHeight() ? "True" : "False");
            }
            break;
        }
        default:
            THROWM(Base::ValueError, "PythonConverter: Constraint Type not supported")
    }

    // Append active/driving flags
    if (!constraint->isActive || !constraint->isDriving) {
        res += constraint->isActive ? ", True" : ", False";
        if (constraint->isDimensional()) {
            res += constraint->isDriving ? ", True" : ", False";
        }
    }

    // Encapsulate everything correctly
    return "Sketcher.Constraint('" + res + ")";
}

namespace
{
bool isSafeExpression(std::string_view expr)
{
    static constexpr std::array<std::string_view, 25> allowedNames = {
        "Part",        "App",           "Sketcher",       "Vector",
        "LineSegment", "ArcOfCircle",   "Circle",         "Point",
        "Ellipse",     "ArcOfEllipse",  "Hyperbola",      "ArcOfHyperbola",
        "Parabola",    "ArcOfParabola", "BSplineCurve",   "Constraint",
        "True",        "False",         "lastGeoId",      "lastConstraintId",
        "geoList",     "constrGeoList", "constraintList", "exposeInternalGeometry",
        "len",
    };

    size_t i = 0;
    while (i < expr.size()) {
        unsigned char c = expr[i];
        if (std::isspace(c)
            || std::string_view("()[],.+-").find(static_cast<char>(c)) != std::string_view::npos) {
            i++;
        }
        else if (std::isdigit(c)) {
            while (i < expr.size()
                   && (std::isalnum(static_cast<unsigned char>(expr[i])) || expr[i] == '.')) {
                i++;
            }
        }
        else if (std::isalpha(c) || c == '_') {
            size_t start = i;
            while (i < expr.size()
                   && (std::isalnum(static_cast<unsigned char>(expr[i])) || expr[i] == '_')) {
                i++;
            }
            if (std::ranges::find(allowedNames, expr.substr(start, i - start)) == allowedNames.end()) {
                return false;
            }
        }
        else if (c == '\'') {
            i++;
            while (i < expr.size() && expr[i] != '\'') {
                i += (expr[i] == '\\') ? 2 : 1;
            }
            if (i >= expr.size()) {
                return false;
            }
            i++;
        }
        else {
            return false;
        }
    }
    return true;
}

bool isSafeLine(std::string_view line)
{
    while (!line.empty() && std::isspace(static_cast<unsigned char>(line.back()))) {
        line.remove_suffix(1);
    }
    if (line.empty() || line.front() == '#') {
        return true;
    }

    static constexpr std::array<std::string_view, 8> exactLines = {
        "lastGeoId = len(ActiveSketch.Geometry)",
        "lastConstraintId = len(ActiveSketch.Constraints)",
        "geoList = []",
        "constrGeoList = []",
        "constraintList = []",
        "del geoList",
        "del constrGeoList",
        "del constraintList",
    };
    if (std::ranges::find(exactLines, line) != exactLines.end()) {
        return true;
    }

    static constexpr std::array<std::string_view, 8> callPrefixes = {
        "geoList.append(",
        "constrGeoList.append(",
        "constraintList.append(",
        "objectStr.addGeometry(",
        "objectStr.addConstraint(",
        "objectStr.exposeInternalGeometry(",
        "objectStr.renameConstraint(",
        "objectStr.setExpression(",
    };
    for (auto prefix : callPrefixes) {
        if (line.starts_with(prefix) && line.ends_with(')')) {
            return isSafeExpression(line.substr(prefix.size(), line.size() - prefix.size() - 1));
        }
    }
    return false;
}
}  // namespace

bool PythonConverter::isSafeClipboardScript(const std::string& script)
{
    size_t pos = 0;
    while (pos <= script.size()) {
        size_t end = script.find('\n', pos);
        if (end == std::string::npos) {
            end = script.size();
        }
        if (!isSafeLine(std::string_view(script).substr(pos, end - pos))) {
            return false;
        }
        pos = end + 1;
    }
    return true;
}

std::vector<std::string> PythonConverter::multiLine(std::string&& singlestring)
{
    std::vector<std::string> tokens;
    split_regex(tokens, singlestring, boost::regex("(\n)+"));
    return tokens;
}

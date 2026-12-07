// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2023 Werner Mayer <wmayer[at]users.sourceforge.net>     *
 *                                                                         *
 *   This file is part of FreeCAD.                                         *
 *                                                                         *
 *   FreeCAD is free software: you can redistribute it and/or modify it    *
 *   under the terms of the GNU Lesser General Public License as           *
 *   published by the Free Software Foundation, either version 2.1 of the  *
 *   License, or (at your option) any later version.                       *
 *                                                                         *
 *   FreeCAD is distributed in the hope that it will be useful, but        *
 *   WITHOUT ANY WARRANTY; without even the implied warranty of            *
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU      *
 *   Lesser General Public License for more details.                       *
 *                                                                         *
 *   You should have received a copy of the GNU Lesser General Public      *
 *   License along with FreeCAD. If not, see                               *
 *   <https://www.gnu.org/licenses/>.                                      *
 *                                                                         *
 **************************************************************************/


#include <iomanip>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include <Standard_Version.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>
#include <Interface_InterfaceModel.hxx>
#include <Interface_Static.hxx>
#include <StepBasic_ProductDefinition.hxx>
#include <StepRepr_MappedItem.hxx>
#include <StepRepr_NextAssemblyUsageOccurrence.hxx>
#include <StepRepr_Representation.hxx>
#include <StepRepr_RepresentationMap.hxx>
#include <TDF_LabelSequence.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>


#include "ReaderStep.h"
#include <App/Application.h>
#include <Base/Exception.h>
#include <Base/Parameter.h>
#include <Mod/Part/App/encodeFilename.h>

using namespace Import;

namespace
{
// Instances the assembly structure of the file expands to, every use of a shared product or
// mapped representation counted. Memoised: the cost follows the entity count, not the result.
double expandedInstances(const Handle(Interface_InterfaceModel) & model)
{
    using Node = const Standard_Transient*;
    std::unordered_map<Node, std::vector<Node>> uses;
    std::unordered_set<Node> used;
    auto link = [&](const Handle(Standard_Transient) & parent,
                    const Handle(Standard_Transient) & child) {
        if (!parent.IsNull() && !child.IsNull()) {
            uses[parent.get()].push_back(child.get());
            used.insert(child.get());
        }
    };
    for (int i = 1; i <= model->NbEntities(); ++i) {
        const Handle(Standard_Transient) entity = model->Value(i);
        if (auto usage = Handle(StepRepr_NextAssemblyUsageOccurrence)::DownCast(entity)) {
            link(usage->RelatingProductDefinition(), usage->RelatedProductDefinition());
        }
        else if (auto rep = Handle(StepRepr_Representation)::DownCast(entity)) {
            for (int j = 1; j <= rep->NbItems(); ++j) {
                auto mapped = Handle(StepRepr_MappedItem)::DownCast(rep->ItemsValue(j));
                if (!mapped.IsNull() && !mapped->MappingSource().IsNull()) {
                    link(rep, mapped->MappingSource()->MappedRepresentation());
                }
            }
        }
    }

    struct Frame
    {
        Node node;
        const std::vector<Node>* children;
        std::size_t next {0};
        double sum {0.0};
    };
    static const std::vector<Node> none;
    std::unordered_map<Node, double> known;  // negative while the node is being expanded
    auto open = [&](Node node) {
        known[node] = -1.0;
        auto it = uses.find(node);
        return Frame {node, it == uses.end() ? &none : &it->second};
    };
    double total = 0.0;
    for (const auto& root : uses) {
        if (used.count(root.first) != 0) {
            continue;
        }
        std::vector<Frame> stack {open(root.first)};
        while (!stack.empty()) {
            Frame& top = stack.back();
            if (top.next < top.children->size()) {
                Node child = (*top.children)[top.next++];
                auto it = known.find(child);
                if (it == known.end()) {
                    stack.push_back(open(child));
                }
                else if (it->second >= 0.0) {
                    top.sum += it->second;
                }
                // a use of a node that is still being expanded is a cycle: not counted
                continue;
            }
            const double count = top.children->empty() ? 1.0 : top.sum;
            known[top.node] = count;
            stack.pop_back();
            (stack.empty() ? total : stack.back().sum) += count;
        }
    }
    return total;
}
}  // namespace

ReaderStep::ReaderStep(const Base::FileInfo& file)  // NOLINT
    : file {file}
{
#if OCC_VERSION_HEX >= 0x070800
    codePage = Resource_FormatType_UTF8;
#endif
}

void ReaderStep::read(Handle(TDocStd_Document) hDoc, const Message_ProgressRange& theProgress)
{
    readFile(hDoc, theProgress, true);

    // Files whose shapes are not attached to a PRODUCT (some CONFIG_CONTROL_DESIGN writers)
    // give nothing in product mode; read their shape representations directly instead.
    TDF_LabelSequence shapes;
    XCAFDoc_DocumentTool::ShapeTool(hDoc->Main())->GetFreeShapes(shapes);
    if (shapes.IsEmpty()) {
        readFile(hDoc, theProgress, false);
    }
}

void ReaderStep::checkInstanceBudget(const Handle(Interface_InterfaceModel) & model) const
{
    // A few kilobytes of nested assemblies can expand to billions of instances (GH-31724),
    // and the OCCT transfer itself already takes exponential time on them.
    const long limit = App::GetApplication()
                           .GetParameterGroupByPath(
                               "User parameter:BaseApp/Preferences/Mod/Import/hSTEP"
                           )
                           ->GetInt("MaxInstances", defaultMaxInstances);
    if (limit <= 0) {
        return;
    }
    const double count = expandedInstances(model);
    if (count > static_cast<double>(limit)) {
        std::ostringstream msg;
        msg << "STEP file '" << file.fileName() << "' expands to " << std::scientific
            << std::setprecision(2) << count << " part instances, more than the limit of " << limit
            << ". Raise or disable (0) the limit in parameter "
               "BaseApp/Preferences/Mod/Import/hSTEP/MaxInstances to import it anyway.";
        throw Base::RuntimeError(msg.str());
    }
}

void ReaderStep::readFile(
    Handle(TDocStd_Document) hDoc,
    const Message_ProgressRange& theProgress,
    bool productMode
)
{
    std::string utf8Name = file.filePath();
    std::string name8bit = Part::encodeFilename(utf8Name);
    STEPCAFControl_Reader aReader;
    aReader.SetColorMode(true);
    aReader.SetNameMode(true);
    aReader.SetLayerMode(true);
    aReader.SetSHUOMode(true);
#if OCC_VERSION_HEX < 0x070800
    const int oldMode = Interface_Static::IVal("read.step.product.mode");
    Interface_Static::SetIVal("read.step.product.mode", productMode ? 1 : 0);
    const IFSelect_ReturnStatus status = aReader.ReadFile(name8bit.c_str());
    Interface_Static::SetIVal("read.step.product.mode", oldMode);
    if (status != IFSelect_RetDone) {
#else
    Handle(StepData_StepModel) aStepModel = new StepData_StepModel;
    aStepModel->InternalParameters.InitFromStatic();
    aStepModel->InternalParameters.ReadProductMode = productMode;
    aStepModel->SetSourceCodePage(codePage);
    if (aReader.ReadFile(name8bit.c_str(), aStepModel->InternalParameters) != IFSelect_RetDone) {
#endif
        throw Base::FileException("Cannot read STEP file", file);
    }

    checkInstanceBudget(aReader.Reader().WS()->Model());
    aReader.Transfer(hDoc, theProgress);
}

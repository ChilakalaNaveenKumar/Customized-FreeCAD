// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   Copyright (c) 2022 Werner Mayer <wmayer[at]users.sourceforge.net>     *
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


#pragma once

#include <Mod/Mesh/App/Core/MeshKernel.h>
#include <Mod/Mesh/MeshGlobal.h>
#include <Base/Color.h>
#include <iosfwd>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <vector>
#include <xercesc/util/XercesDefs.hpp>

namespace XERCES_CPP_NAMESPACE
{
class DOMDocument;
class DOMElement;
class DOMNode;
class DOMNodeList;
class DOMElement;
class DOMNode;
class DOMNamedNodeMap;
class XercesDOMParser;
}  // namespace XERCES_CPP_NAMESPACE

namespace zipios
{
class FileCollection;
}

namespace MeshCore
{

/** Loads the mesh object from data in 3MF format. */
class MeshExport Reader3MF
{
public:
    /*!
     * \brief Reader3MF
     * \param str
     *
     * Passes an input stream to the constructor.
     */
    explicit Reader3MF(std::istream& str);

    /*!
     * \brief Reader3MF
     * \param filename
     *
     * Passes a file name to the constructor
     */
    explicit Reader3MF(const std::string& filename);
    ~Reader3MF();
    /*!
     * \brief Load the mesh from the input stream or file
     * \return true on success and false otherwise
     */
    bool Load();
    std::vector<int> GetMeshIds() const;
    const MeshKernel& GetMesh(int id) const
    {
        return meshes.at(id).kernel;
    }
    const Base::Matrix4D& GetTransform(int id) const
    {
        return meshes.at(id).transform;
    }
    const std::string& GetName(int id) const
    {
        return meshes.at(id).name;
    }
    /// One colour per facet of the mesh, or empty when the object has no colours.
    const std::vector<Base::Color>& GetColors(int id) const
    {
        return meshes.at(id).colors;
    }

private:
    struct Component
    {
        int id = -1;
        int objectId = -1;
        std::string path;
        std::string name;
        Base::Matrix4D transform;
    };
    static std::unique_ptr<XERCES_CPP_NAMESPACE::XercesDOMParser> makeDomParser();
    bool TryLoad();
    bool LoadModel(std::istream&);
    bool LoadModel(std::istream&, const Component&);
    bool TryLoadModel(std::istream&, const Component&);
    bool LoadModel(XERCES_CPP_NAMESPACE::DOMDocument&, const Component&);
    bool LoadResourcesAndBuild(XERCES_CPP_NAMESPACE::DOMElement*, const Component&);
    bool LoadResources(XERCES_CPP_NAMESPACE::DOMNodeList*, const Component&);
    bool LoadBuild(XERCES_CPP_NAMESPACE::DOMNodeList*);
    bool LoadBuildObject(XERCES_CPP_NAMESPACE::DOMNodeList*);
    bool LoadItems(XERCES_CPP_NAMESPACE::DOMNodeList*);
    void LoadItem(XERCES_CPP_NAMESPACE::DOMNamedNodeMap*);
    bool LoadBuildItems(XERCES_CPP_NAMESPACE::DOMNodeList*);
    void LoadBuildItem(XERCES_CPP_NAMESPACE::DOMNamedNodeMap*);
    bool LoadObject(XERCES_CPP_NAMESPACE::DOMNodeList*, const Component&);
    void LoadComponents(XERCES_CPP_NAMESPACE::DOMNodeList*, int id);
    void LoadComponent(XERCES_CPP_NAMESPACE::DOMNodeList*, int id);
    void LoadComponent(XERCES_CPP_NAMESPACE::DOMNamedNodeMap*, int id);
    void LoadMesh(XERCES_CPP_NAMESPACE::DOMNodeList*, int id, const Component&, const std::string& name);
    void LoadVertices(XERCES_CPP_NAMESPACE::DOMNodeList*, MeshPointArray&);
    void ReadVertices(XERCES_CPP_NAMESPACE::DOMNodeList*, MeshPointArray&);
    static float UnitScaleToMillimetre(const XMLCh* unit);
    void LoadTriangles(XERCES_CPP_NAMESPACE::DOMNodeList*, MeshFacetArray&, std::vector<Base::Color>&);
    void ReadTriangles(XERCES_CPP_NAMESPACE::DOMNodeList*, MeshFacetArray&, std::vector<Base::Color>&);
    void LoadColorGroups(XERCES_CPP_NAMESPACE::DOMElement*);
    std::optional<Base::Color> FindColor(
        const XERCES_CPP_NAMESPACE::DOMNode* pid,
        const XERCES_CPP_NAMESPACE::DOMNode* pindex
    ) const;
    bool LoadMeshFromComponents();
    std::optional<Base::Matrix4D> ReadTransform(XERCES_CPP_NAMESPACE::DOMNode*);

private:
    std::vector<Component> components;
    float unitScale {1.0F};
    struct MeshKernelAndTransform
    {
        MeshKernel kernel;
        Base::Matrix4D transform;
        std::string name;
        int objectId = -1;
        std::vector<Base::Color> colors;
    };
    std::vector<MeshKernelAndTransform> meshes;
    std::map<std::string, std::vector<std::optional<Base::Color>>> colorGroups;
    const XERCES_CPP_NAMESPACE::DOMNode* objectPid {nullptr};
    const XERCES_CPP_NAMESPACE::DOMNode* objectPindex {nullptr};
    std::unique_ptr<zipios::FileCollection> file;
    std::unique_ptr<std::istream> zip;
};

}  // namespace MeshCore

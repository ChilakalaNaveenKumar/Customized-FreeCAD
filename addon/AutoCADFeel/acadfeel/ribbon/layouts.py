"""Ribbon layouts. Entry forms: "Cmd|Label" large; [..] small stack; ("G","Cmd|Label"[,filter]) group dropdown;
("M","Label","IconCmd",[children]) explicit dropdown."""
from .icons import AMBER, BLUE, TEAL, GREEN

DRAW = ("Draw", AMBER, [["Draft_Line|Line", "Draft_Wire|Polyline", "Draft_Rectangle|Rectangle"],
                        ["Draft_Circle|Circle", ("G", "Draft_ArcTools|Arc")]])


LAYERS_BIM = ("Layers", BLUE, ["BIM_Layers|Layers", ["Draft_Layer|New Layer", "Draft_AddToLayer|Add to Layer"]])
LAYERS_DRAFT = ("Layers", BLUE, ["Draft_LayerManager|Layers", ["Draft_Layer|New Layer", "Draft_AddToLayer|Add to Layer"]])


def _modify(copy):
    return ("Modify", BLUE, [[ "Draft_Move|Move", copy, "Draft_Rotate|Rotate"],
                             ["Draft_Offset|Offset", "Draft_Trimex|Trim", "Draft_Mirror|Mirror"],
                             ["Draft_Scale|Scale", ("G", "Draft_ArrayTools|Array")]])


VIEW = ("View", TEAL, [
    ("Navigate", TEAL, ["ACADFeel_Orbit|Orbit", "ACADFeel_Pan|Pan", "Std_ViewBoxZoom|Zoom Box", "Std_ViewFitAll|Extents"]),
    ("Views", TEAL, [["Std_ViewTop|Top", "Std_ViewFront|Front", "Std_ViewRight|Right"], "Std_ViewIsometric|Iso"]),
    ("Camera", TEAL, [["Std_OrthographicCamera|Orthographic", "Std_PerspectiveCamera|Perspective"]]),
    ("Style", TEAL, [("G", "Std_DrawStyle|Draw Style", ["Std_DrawStyleWireframe", "Std_DrawStyleHiddenLine",
                                                         "Std_DrawStyleAsIs", "Std_DrawStyleShaded",
                                                         "Std_DrawStyleFlatLines"]), "Std_ToggleTransparency|X-ray"]),
    ("Section", TEAL, ["Arch_SectionPlane|Section Plane", "Std_ToggleClipPlane|Clip View"]),
    ("Scenes", TEAL, ["BIM_Views|Views Manager"]),
])

DIM_BIM = ("M", "Dimensions", "BIM_DimensionAligned", ["BIM_DimensionAligned|Aligned",
           "BIM_DimensionHorizontal|Horizontal", "BIM_DimensionVertical|Vertical"])

BIM = [
    ("Home", AMBER, [DRAW, _modify("BIM_Copy|Copy"), LAYERS_BIM]),
    ("Build", AMBER, [
        ("Walls", AMBER, ["Arch_Wall|Wall", "Arch_CurtainWall|Curtain Wall", "BIM_Column|Column", "BIM_Beam|Beam"]),
        ("Openings", AMBER, [("M", "Door", "ACADFeel_PlaceDoor", ["ACADFeel_PlaceDoor|Door (typed size & position)", "BIM_Door|Door (click to place)"]),
                             ("M", "Window", "ACADFeel_PlaceWindow", ["ACADFeel_PlaceWindow|Window (typed size & position)", "Arch_Window|Window (click to place)"])]),
        ("Floors", AMBER, ["BIM_Slab|Slab", "Arch_Stairs|Stairs", "Arch_Roof|Roof"]),
        ("Project", AMBER, ["Arch_Site|Site", "Arch_Building|Building", "Arch_Level|Level", "Arch_Space|Space"])]),
    ("Annotate", AMBER, [
        ("Text", AMBER, [["BIM_Text|Text", "Draft_Label|Label", "BIM_Leader|Leader"]]),
        ("Dimensions", AMBER, [DIM_BIM, "Draft_Hatch|Hatch"]),
        ("Grids", AMBER, [["Arch_Axis|Axis", "Arch_Grid|Grid"], "Arch_SectionPlane|Section Plane"]),
        ("2D Views", AMBER, ["BIM_Create2DViews|2D Views", "BIM_TDPage|Page", "BIM_TDView|Page View"])]),
    ("View", TEAL, VIEW[2]),
    ("Manage", BLUE, [
        ("Project", BLUE, ["BIM_Setup|Project Setup", "BIM_Preflight|Preflight"]),
        ("Data", BLUE, ["BIM_Layers|Layers", "BIM_Material|Material", "Arch_Schedule|Schedule",
                        "BIM_IfcProperties|IFC Properties"])]),
]

CAM = [
    ("Job", GREEN, [("Job", GREEN, ["CAM_Job|New Job", "CAM_ToolBitDock|Toolbits", "CAM_Sanity|Sanity Check",
                                    "CAM_Post|Post Process"])]),
    ("Operations", GREEN, [
        ("2D", GREEN, ["CAM_Profile|Profile", "CAM_Pocket_Shape|Pocket", "CAM_MillFace|Face", "CAM_Slot|Slot"]),
        ("Holes", GREEN, ["CAM_Drilling|Drill", "CAM_Helix|Helix"]),
        ("3D", GREEN, ["CAM_Adaptive|Adaptive", "CAM_Pocket3D|3D Pocket"]),
        ("Text", GREEN, [("G", "CAM_EngraveTools|Engrave")])]),
    ("Modify", GREEN, [("Modify", GREEN, [("G", "CAM_DressupTools|Dressups"), "CAM_OperationCopy|Copy",
                                         "CAM_Array|Array", "CAM_OpActiveToggle|Toggle Op"])]),
    ("Simulate", GREEN, [("Simulate", GREEN, [("G", "CAM_SimTools|Simulator"), "CAM_Inspect|Inspect"])]),
    ("View", TEAL, VIEW[2]),
]

DRAFT = [
    ("Home", AMBER, [DRAW, _modify("Draft_Clone|Clone"), LAYERS_DRAFT]),
    ("Annotate", AMBER, [("Annotate", AMBER, [["Draft_Text|Text", "Draft_Label|Label", "Draft_ShapeString|Shape Text"],
                                              "Draft_Dimension|Dimension", "Draft_Hatch|Hatch",
                                              "Draft_AnnotationStyleEditor|Styles"])]),
    ("View", TEAL, VIEW[2]),
]

BY_WB = {"BIMWorkbench": BIM, "CAMWorkbench": CAM, "DraftWorkbench": DRAFT}
OTHER = [("View", TEAL, VIEW[2])]
QUICK = ["Std_New", "Std_Open", "Std_Save", "Std_Undo", "Std_Redo", "Std_Refresh"]

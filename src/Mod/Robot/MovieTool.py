# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile
import FreeCAD, FreeCADGui, RobotGui

x = 1920
y = 1080
Background = "White"

OutDir = os.path.join(tempfile.gettempdir(), "Movie")

# Set these to the trajectory and robot objects before calling run()
Trajectory = None
Robot = None


def run():
    os.makedirs(OutDir, exist_ok=True)
    Tool = Robot.Tool
    Tool = Tool.inverse()
    # duration in seconds time the pictures per second gives the size
    size = int(Trajectory.Duration * 24.0)
    for l in range(size):
        Robot.Tcp = Trajectory.position(l / 24.0).multiply(Tool)
        FreeCADGui.updateGui()
        FreeCADGui.ActiveDocument.ActiveView.saveImage(
            os.path.join(OutDir, f"Rob_{l}.jpg"), x, y, Background
        )

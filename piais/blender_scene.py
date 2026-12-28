# SPDX-FileCopyrightText: 2025-2026 Taihong Yang
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This file runs inside Blender and calls its Python API (bpy), so unlike the rest of the
# repository it is under the GNU GPL, version 3 or later (LICENSES/GPL-3.0-or-later.txt).
# The other modules never import it; piais/render.py starts it in a separate process.
"""Render a point cloud lit by a lamp at the camera.

blender -b --factory-startup --python blender_scene.py -- scene.json
"""

import json
import sys

import bpy

# Lamp and render settings of the original PIAIS scene.
POINT_RADIUS = 0.008  # metres
LAMP_POWER = 1000.0  # watts
LAMP_COLOR = (0.97871995, 1.0, 0.86256492)
LAMP_RADIUS = 0.87459499  # metres; a large lamp gives soft shadows
LAMP_CONE = 0.89806533  # radians, full angle (51.5 degrees); widened for wider cameras
LAMP_BLEND = 0.90462136  # share of the spot cone that fades out
WORLD_GREY = 0.05087609  # faint ambient light, also the background
SAMPLES = 10
CLIP = (0.001, 20.0)  # metres; farther points are not rendered


def look_forward(obj):
    """Put a camera or lamp at the origin, looking along +z with y down."""
    obj.location = (0, 0, 0)
    obj.rotation_euler = (3.14159265, 0, 0)
    bpy.context.collection.objects.link(obj)


def add_points(ply):
    """Import the cloud and turn every vertex into a small sphere."""
    bpy.ops.wm.ply_import(filepath=ply)
    cloud = bpy.context.selected_objects[0]
    group = bpy.data.node_groups.new("points", "GeometryNodeTree")
    group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    source = group.nodes.new("NodeGroupInput")
    sink = group.nodes.new("NodeGroupOutput")
    points = group.nodes.new("GeometryNodeMeshToPoints")
    points.inputs["Radius"].default_value = POINT_RADIUS
    group.links.new(source.outputs[0], points.inputs["Mesh"])
    group.links.new(points.outputs["Points"], sink.inputs[0])
    cloud.modifiers.new("points", "NODES").node_group = group


def add_camera(width, height, K):
    fx, fy, cx, cy = K[0][0], K[1][1], K[0][2], K[1][2]
    camera = bpy.data.cameras.new("camera")
    camera.sensor_fit = "HORIZONTAL"
    camera.lens = fx * camera.sensor_width / width
    camera.shift_x = (width / 2 - cx) / width
    camera.shift_y = (cy - height / 2) / width * (fx / fy)
    camera.clip_start, camera.clip_end = CLIP
    look_forward(obj := bpy.data.objects.new("camera", camera))
    bpy.context.scene.camera = obj
    return camera.angle_x


def add_lamp(cone):
    lamp = bpy.data.lights.new("lamp", "SPOT")
    lamp.energy = LAMP_POWER
    lamp.color = LAMP_COLOR
    lamp.shadow_soft_size = LAMP_RADIUS
    lamp.spot_size = cone
    lamp.spot_blend = LAMP_BLEND
    look_forward(bpy.data.objects.new("lamp", lamp))


def main():
    with open(sys.argv[sys.argv.index("--") + 1]) as f:
        job = json.load(f)
    width, height, K = job["width"], job["height"], job["K"]

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    add_points(job["ply"])
    add_lamp(cone=max(LAMP_CONE, add_camera(width, height, K)))

    scene = bpy.context.scene
    background = scene.world.node_tree.nodes["Background"].inputs
    background["Color"].default_value = (WORLD_GREY, WORLD_GREY, WORLD_GREY, 1)

    render = scene.render
    render.engine = "CYCLES"
    render.threads_mode, render.threads = "FIXED", job["threads"]
    render.resolution_x, render.resolution_y = width, height
    render.resolution_percentage = 100
    render.pixel_aspect_x = max(1, K[1][1] / K[0][0])
    render.pixel_aspect_y = max(1, K[0][0] / K[1][1])
    scene.view_settings.view_transform = "AgX"

    cycles = scene.cycles
    cycles.device = "CPU"
    cycles.samples = SAMPLES
    cycles.use_adaptive_sampling = False
    cycles.use_denoising = False
    cycles.caustics_reflective = cycles.caustics_refractive = False
    cycles.max_bounces, cycles.diffuse_bounces = 8, 1

    for name in dir(render):
        if name.startswith("use_stamp_"):
            setattr(render, name, False)  # no paths or dates in the image metadata
    render.image_settings.file_format = "PNG"
    render.image_settings.color_mode = "RGB"
    render.filepath = job["output"]
    bpy.ops.render.render(write_still=True)


main()

"""printharness: the scaffolding for designing, checking, slicing and
rendering 3D prints (OpenSCAD / manifold3d / trimesh / Blender / OrcaSlicer).

Modules:
    apps        where OpenSCAD, Blender, OrcaSlicer and ffmpeg live (env overrides)
    openscad    export parts from .scad, checked to be single watertight bodies
    meshcheck   watertight / body count, collisions, insertion sweeps, snap strain,
                section plots
    project3mf  multi-plate Bambu/Orca project 3MF with per-object settings
    slicecheck  slice a 3MF with the OrcaSlicer CLI; grams and time per plate
    render      Blender stills and turntable GIFs (serial)
    flat_sign   2D-art-to-multi-colour face-down sign helpers (shapely + manifold3d)
"""
__version__ = "0.1.0"

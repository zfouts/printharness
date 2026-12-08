"""printharness: the scaffolding for designing, checking, slicing and
rendering 3D prints (SolidCraft / OpenSCAD / manifold3d / trimesh / Blender /
OrcaSlicer).

Modules:
    solidcraft  real CAD models: build or open .sc designs headless, or import a
                supplied mesh as editable solids; exact B-rep checks, each body
                exported laid on its print face
    apps        where OpenSCAD, Blender, OrcaSlicer and ffmpeg live (env overrides)
    openscad    export parts from .scad, checked to be single watertight bodies
    meshcheck   watertight / body count, collisions, insertion sweeps, snap strain,
                section plots; cleaning, comparing and previewing supplied meshes
    project3mf  multi-plate Bambu/Orca project 3MF with per-object settings and
                multi-part, multi-filament objects
    slicecheck  slice a 3MF with the OrcaSlicer CLI; every plate must slice;
                grams and time per plate
    render      Blender stills and turntable GIFs (one Blender at a time, locked)
    flat_sign   2D-art-to-multi-colour face-down sign helpers and lettering
                (shapely + manifold3d)
    strength    beam stresses, Bambu datasheet strengths, safety-factor checks
"""
__version__ = "0.4.0"

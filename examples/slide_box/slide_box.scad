// Slide-lid box: a small worked example for printharness.
// The box prints upright, the lid prints flat; the lid slides into grooves
// from the open end.

/* [Render] */
part = "all"; // [all, box, lid, lid_seated]

/* [Size] */
// Outside size of the box, in mm.
box = [60, 80, 30];
// Wall and floor thickness, in mm.
wall = 2.4;
// Lid thickness, in mm.
lid_t = 2;
// Clearance per side between the lid and its grooves, in mm.
clear = 0.25;
// How far the grooves cut into each side wall, in mm.
groove = 1.2;

$fn = 48;

module rounded_box(size, r) {
    hull() for (x = [r, size[0] - r], y = [r, size[1] - r])
        translate([x, y, 0]) cylinder(r = r, h = size[2]);
}

// groove ledge height, measured down from the top
g_top = 1.2;
g_z = box[2] - g_top - lid_t - 2 * clear;

module box_part() {
    difference() {
        rounded_box(box, 4);
        translate([wall, wall, wall]) cube([box[0] - 2 * wall, box[1] - 2 * wall, box[2]]);
        // grooves along Y, open at the +Y end
        translate([wall - groove, wall, g_z]) cube([box[0] - 2 * wall + 2 * groove, box[1], lid_t + 2 * clear]);
        // the open end above the groove floor, so the lid slides out
        translate([wall, box[1] - wall - 0.01, g_z]) cube([box[0] - 2 * wall, wall + 0.02, box[2]]);
    }
}

// the lid, in its seated position
module lid_part() {
    w = box[0] - 2 * wall + 2 * groove - 2 * clear;
    translate([wall - groove + clear, wall + clear, g_z + clear]) difference() {
        cube([w, box[1] - wall - clear, lid_t]);
        // finger notch near the open end
        translate([w / 2, box[1] - wall - 6, lid_t - 0.8]) cylinder(r = 6, h = 1);
    }
}

if (part == "box") box_part();
else if (part == "lid") translate([0, 0, -(g_z + clear)]) lid_part();   // flat on the bed
else if (part == "lid_seated") lid_part();                                // for fit checks
else if (part == "all") { box_part(); lid_part(); }
else assert(false, str("unknown part: ", part));                          // catches typos

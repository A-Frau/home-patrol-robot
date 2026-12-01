// JGA25-370 motor mount (Motorhalter), L-bracket with cradle
// Home Patrol Robot: 4 of these, one per wheel. Left and right are the SAME part,
// just turned 180 deg on the base (no mirrored version needed).
//
// Layout (motor axis = X):
//   face plate  x in [-plate_t, 0]  : gearbox face bolts here with 2x M3, shaft points to -X (wheel side)
//   cradle      x in [0, cradle_len]: half-round saddle, motor drops in from the top, 1 zip tie holds it
//   foot        under everything    : 4x M3 on the 20 mm base grid
//
// Installed HANGING UNDER the base: the foot is bolted to the underside of the base tile,
// the part is upside down compared to the model (cradle opening and zip tie face the floor).
// The 2 face screws carry the motor; the zip tie only keeps the can in the cradle, so pull it
// tight and turn its lock head to the side, not to the floor.
// Heights (axle = wheel radius, 42.5 mm for the 85 mm wheels, echoed below):
//   base underside   = wheel_r + axis_h
//   lowest point     = wheel_r - plate_w/2  (rounded edge of the face plate)
//   motor underside  = wheel_r - gear_d/2
//
// Print (Bambu A1, PETG): standing on the foot as modelled, no supports.
//   0.2 mm layers, 4 walls, 30-40 % gyroid. Horizontal holes are teardrops (point up).
//
// MEASURE YOUR MOTOR before printing: face hole spacing, boss diameter, shaft length,
// gearbox length vary between JGA25 sellers and gear ratios.

/* [Fit] */
// Fit clearance (total, on diameters). Used for the cradle bore and the boss hole.
clr = 0.2;

/* [JGA25-370 motor] */
// Gearbox diameter
gear_d = 25;
// Gearbox length (depends on ratio, ~19-23 mm). Only used for the preview ghost.
gear_len = 21;
// Motor can length incl. encoder (preview only)
motor_len = 46;
// Distance between the 2 M3 holes in the gearbox face (measure! 17 is common)
face_hole_spacing = 17;
// Bearing boss on the gearbox face (Lagerbuchse)
boss_d = 7;
// Shaft length measured from the gearbox face (measure!)
shaft_len = 12;
// Hub length of your flange coupling (for the warning below)
coupling_hub_len = 8;

/* [Mount] */
// Face plate thickness: thin keeps more shaft free for the coupling
plate_t = 3.5;
// Foot thickness
foot_t = 4;
// Side wall of the cradle
wall = 3;
// Cradle length along the motor (gearbox + part of the can, stop before the encoder)
cradle_len = 38;

/* [Base grid] */
grid = 20;
foot_hole_d = 3.4;
// Foot hole pairs across (Y) at +-grid*n; 1 => +-20 mm
grid_steps_y = 1;

/* [M3 face screws] */
m3_hole_d = 3.4;
// Countersunk head (DIN 7991 M3: 6.0 mm). Flush heads keep the coupling hub clear.
cs_head_d = 6.0;

/* [Zip tie] */
tie_w = 5;
tie_h = 2.5;
// Tie position from the face plate (over the motor can, behind the gearbox)
tie_x = 33;

/* [Robot] */
// Wheel radius = axle height above the floor (85 mm wheels)
wheel_r = 42.5;

/* [Preview] */
show_motor_ghost = true;

$fn = 64;

// ---------------------------------------------------------------- derived
R = (gear_d + clr) / 2;               // cradle bore radius
skin = 1;                              // material between zip tie tunnel and motor
axis_h = foot_t + skin + R;            // motor axis height above the foot bottom
cradle_w = gear_d + 2 * wall;
plate_w = max(cradle_w, face_hole_spacing + cs_head_d + 2 * wall);
foot_w = 2 * grid * grid_steps_y + 10;
foot_len = plate_t + cradle_len;
shaft_free = shaft_len - plate_t;
cs_depth = (cs_head_d - m3_hole_d) / 2;   // 90 deg countersink

// Hanging under the base (see header)
echo(str("Motor axis below the base underside: ", axis_h, " mm"));
echo(str("Base underside above the floor: ", wheel_r + axis_h, " mm"));
echo(str("Ground clearance under the motor: ", wheel_r - gear_d / 2, " mm"));
echo(str("Ground clearance at the lowest point (face plate edge): ", wheel_r - plate_w / 2, " mm"));
echo(str("Free shaft outside the face plate: ", shaft_free, " mm (coupling hub ", coupling_hub_len, " mm)"));
if (shaft_free < coupling_hub_len)
    echo("WARNING: shaft shorter than the coupling hub. The set screw may miss the D-flat: reduce plate_t or check the hub.");
echo(str("Face screws: M3 countersunk, length ~", ceil(plate_t + 2.5), " mm. Do not go deeper than the gearbox threads (~4 mm)."));

// ---------------------------------------------------------------- helpers
// Teardrop hole along +X starting at x0, point toward +Z (prints without support when upright)
module teardrop_x(d, x0, len, y = 0, z = 0) {
    translate([x0, y, z]) rotate([0, 90, 0]) linear_extrude(len)
        hull() {
            circle(d = d);
            translate([-d / 2 * sqrt(2), 0]) square(0.01, center = true);
        }
}

// ---------------------------------------------------------------- parts
module face_plate() {
    hull() {
        translate([-plate_t, -plate_w / 2, 0]) cube([plate_t, plate_w, axis_h]);
        translate([-plate_t, 0, axis_h]) rotate([0, 90, 0]) cylinder(d = plate_w, h = plate_t);
    }
}

module cradle() {
    translate([0, -cradle_w / 2, 0]) cube([cradle_len, cradle_w, axis_h]);
}

module foot() {
    translate([-plate_t, -foot_w / 2, 0]) cube([foot_len, foot_w, foot_t]);
}

module foot_holes() {
    x0 = -plate_t + foot_len / 2 - grid / 2;
    for (x = [x0, x0 + grid], s = [-1, 1])
        translate([x, s * grid * grid_steps_y, -0.01]) cylinder(d = foot_hole_d, h = foot_t + 0.02);
}

module mount() {
    difference() {
        union() {
            face_plate();
            cradle();
            foot();
        }

        // Motor saddle (open at the top)
        translate([0, 0, axis_h]) rotate([0, 90, 0]) cylinder(r = R, h = cradle_len + 1);

        // Shaft / bearing boss hole
        teardrop_x(boss_d + 0.6, -plate_t - 0.01, plate_t + 0.02, 0, axis_h);

        // 2x M3 face screws, horizontal, countersunk on the wheel side
        for (s = [-1, 1]) {
            teardrop_x(m3_hole_d, -plate_t - 0.01, plate_t + 0.02, s * face_hole_spacing / 2, axis_h);
            translate([-plate_t - 0.01, s * face_hole_spacing / 2, axis_h])
                rotate([0, 90, 0]) cylinder(h = cs_depth + 0.01, d1 = cs_head_d, d2 = m3_hole_d);
        }

        // Zip tie tunnel under the motor, exits beside the cradle walls
        translate([tie_x - tie_w / 2, -(cradle_w / 2 + 3), foot_t - tie_h])
            cube([tie_w, cradle_w + 6, tie_h + 0.01]);

        foot_holes();
    }
}

// ---------------------------------------------------------------- output
mount();

if (show_motor_ghost) %translate([0, 0, axis_h]) {
    rotate([0, 90, 0]) cylinder(d = gear_d, h = gear_len);                     // gearbox
    translate([gear_len, 0, 0]) rotate([0, 90, 0]) cylinder(d = 24.4, h = motor_len);
    translate([-shaft_len, 0, 0]) rotate([0, 90, 0]) cylinder(d = 4, h = shaft_len); // shaft
}

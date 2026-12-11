// Rear sensor holder (Sensorhalter hinten): 1x HC-SR04, centre, low, tilted up so the
// beam misses the floor. Same pod as the front bracket (cad/lib_hcsr04.scad).
//
// Same coordinates as cad/base_tile.scad: X = length, +X = FRONT, Y = left, Z = up,
// base underside at z = 0, base top at z = 4, ribs down to z = -6.
//
// Build: a shelf presses flat against the base underside (grooves for the centre rib and
// the rear perimeter rib) and reaches back past the base edge; the pod hangs under it,
// facing backwards, tilted `tilt` deg up.
//   - 2x M3 x 16 from the top through the base rear holes (x = -142, y = +-12), nut traps
//     under the shelf.
//   - Board upside down (pins up), Dupont plugs go up through the shelf slot behind the
//     base edge. Push the board in from the robot side (pocket opens forward) until the lip clicks.
//
// Print (A1, PETG): print_pose = true (shelf top on the bed, pod up). No supports.

/* [Output] */
print_pose = false;
show_ghosts = true;

/* [Clearance] */
// Total clearance on the transducer bores and board pocket (tolerance test pending)
clr = 0.2;

/* [Layout] */
// Beam tilt up from horizontal (deg)
tilt = 5;
shelf_t = 10;
// Pod front face centre x (behind the base edge)
pod_x = -172;
pad_r = 5.5;
nut_af = 5.5;
nut_trap_h = 3;

/* [Base (must match base_tile.scad)] */
plate_t = 4;
base_l = 300;
base_w = 250;
rib_h = 6;
rib_t = 2.4;
rear_sensor_holes = [[-142, -12], [-142, 12]];
hole_d = 3.4;
axle_x = 117.5;
wheel_d = 85;
// Base underside above the floor (echo of motor_mount_jga25.scad)
underside_h = 60.1;

$fn = 40;

use <lib_hcsr04.scad>
us_half_v = [22.5 + clr / 2 + 2.5, 10 + clr / 2 + 2.5];
us_depth_v = 12 + 1 + 1.6 + 0.4 + 1.2;
us_hdr_v = [-(12 + 1) - 5, -(12 + 1) + 0.5];

L2 = base_l / 2;
W2 = base_w / 2;
pod_z = -shelf_t - us_half_v[1] - 0.5;   // 0.5 extra: the tilted top corner stays under the shelf

// ---------------------------------------------------------------- checks + echo
// pod faces -X and is tilted: local [x, z] -> world x = pod_x - x cos(tilt) + z sin(tilt).
// The header slot leans towards the base with the tilt: check it up to the shelf top.
for (x = us_hdr_v, z = [us_half_v[1], us_half_v[1] + shelf_t + 1])
    assert(pod_x - x * cos(tilt) + z * sin(tilt) < -L2 - 0.5, "header slot is under the base (no room for the plugs)");
assert(len(rear_sensor_holes) == 2);
beam_h = underside_h + pod_z;
echo(str("Rear holder: sensor centre ", beam_h, " mm above the floor, tilted ", tilt, " deg up; beam centre reaches ",
         beam_h + 1000 * tan(tilt), " mm height at 1 m. Lowest point about ", beam_h - us_half_v[1] - us_depth_v * sin(tilt),
         " mm."));
echo(str("Rear reaches x = ", pod_x, " (base edge ", -L2, ", rear wheels ", -axle_x - wheel_d / 2, ")"));
echo("Screws: 2x M3 x 16 from the top, nut traps under the shelf");

// ---------------------------------------------------------------- shapes
module pod_place() { translate([pod_x, 0, pod_z]) rotate([0, tilt, 0]) rotate([0, 0, 180]) children(); }

module holder() {
    difference() {
        union() {
            // shelf: pads + pod footprint
            translate([0, 0, -shelf_t]) linear_extrude(shelf_t) hull() {
                for (h = rear_sensor_holes) translate(h) circle(r = pad_r);
                translate([pod_x, -us_half_v[0]]) square([us_depth_v + 4, 2 * us_half_v[0]]);
            }
            // pod, joined to the shelf
            hull() {
                pod_place() us_pod_outer(clr);
                translate([pod_x, -us_half_v[0], -shelf_t]) cube([us_depth_v, 2 * us_half_v[0], 1]);
            }
        }
        // base rib grooves: centre rib along X, rear perimeter rib
        g = rib_t + 0.6;
        gh = rib_h + 0.5;
        translate([-L2 - 0.3, -g / 2, -gh]) cube([L2, g, gh + 1]);
        translate([-L2 - 0.3, -W2, -gh]) cube([g, base_w, gh + 1]);
        // print pose has -Z up: teardrop tips to -Z
        pod_place() us_pod_cuts(clr, shelf_t + us_half_v[1] + 8, -1);
        for (h = rear_sensor_holes) translate([h[0], h[1], -shelf_t - 1]) {
            cylinder(d = hole_d, h = shelf_t + 2);
            cylinder(d = nut_af / cos(30), h = nut_trap_h + 1, $fn = 6);   // 5.5 holds the nut (tolerance test 2)
        }
    }
}

if (print_pose) rotate([180, 0, 0]) holder();
else {
    color("Orange") holder();
    if (show_ghosts) %translate([-L2, -60, 0]) cube([40, 120, plate_t]);
}

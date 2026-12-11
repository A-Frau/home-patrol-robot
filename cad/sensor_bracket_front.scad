// Front sensor bracket (Sensorhalter vorne) + later front bumper (Stossfänger)
// Holds 3x HC-SR04 at 0 deg and +-30 deg, low at the front, under the base level,
// tilted `tilt` deg up (like the rear one) so the beam misses the floor.
//
// Same coordinates as cad/base_tile.scad: X = length, +X = FRONT, Y = left, Z = up,
// base underside at z = 0, base top at z = 4, ribs down to z = -6.
//
// Build: a shelf (shelf_t thick) presses flat against the base underside (grooves for the
// base ribs) and reaches forward past the base edge. The 3 sensor pods hang under it.
//   - 4x M3 x 16 from the top through the base front holes (x = 142, y = +-20, +-60),
//     nyloc/hex nut in a trap under the shelf.
//   - The camera mount (cad/camera_mount.scad) bolts through the base AND this shelf at
//     (142, +-8): M3 x 20, nut traps here too.
//   - HC-SR04 boards sit upside down (pins up): Dupont plugs go up through the shelf slots,
//     in front of the base edge. Push each board in from behind until the lip clicks.
//   - Side pods stay clear of the front motor mounts (whole +-5 mm slot range) and wheels.
//   - Camera sits on top of the base, the sensors below it: nothing blocks the beams.
//
// Print (A1, PETG): print_pose = true (shelf top on the bed, pods up). No supports needed
// except the bores (teardrop) and the small snap lips. 3 walls, 15 % infill.

/* [Output] */
print_pose = false;
show_ghosts = true;

/* [Clearance] */
// Total clearance on the transducer bores and board pocket (tolerance test pending)
clr = 0.2;

/* [Layout] */
// Beam tilt up from horizontal (deg), pivot at the pod front face centre
tilt = 5;
shelf_t = 10;
// Centre pod front face x; side pods front-face centre [x, |y|] and angle
center_x = 175;
side_pos = [172, 95];
side_angle = 30;
// Pads around the bolt holes
pad_r = 5.5;
nut_af = 5.5;
nut_trap_h = 3;

/* [Base (must match base_tile.scad)] */
plate_t = 4;
base_l = 300;
base_w = 250;
rib_h = 6;
rib_t = 2.4;
ribs_along_x_at_y = [-40, 0, 40];
front_sensor_holes = [[142, -60], [142, -20], [142, 20], [142, 60]];
camera_holes = [[142, -8], [142, 8]];
hole_d = 3.4;
axle_x = 117.5;
wheel_d = 85;
wheel_gap = 6;
wheel_offset = 17;
mm_plate_t = 3.5;
mm_cradle_len = 38;
mm_foot_w = 50;
mm_adjust_y = 5;
// Base underside above the floor (echo of motor_mount_jga25.scad)
underside_h = 60.1;

$fn = 40;
eps = 0.01;

use <lib_hcsr04.scad>
// lib values (use<> does not import variables)
us_half_v = [22.5 + clr / 2 + 2.5, 10 + clr / 2 + 2.5];
us_depth_v = 12 + 1 + 1.6 + 0.4 + 1.2;
us_hdr_v = [-(12 + 1) - 5, -(12 + 1) + 0.5];

// ---------------------------------------------------------------- derived
L2 = base_l / 2;
W2 = base_w / 2;
mm_plate_y = W2 + wheel_gap - wheel_offset;
mm_foot_len = mm_plate_t + mm_cradle_len;
// Front motor foot footprints (incl. the slot range), [x0, y0, x1, y1]
foot_rects = [for (s = [-1, 1]) let(
        a = s * (mm_plate_y + mm_adjust_y), b = s * (mm_plate_y - mm_foot_len - mm_adjust_y))
    [axle_x - mm_foot_w / 2, min(a, b), axle_x + mm_foot_w / 2, max(a, b)]];
pod_z = -shelf_t - us_half_v[1];
// pods: [x, y, angle]
pods = [[center_x, 0, 0], [side_pos[0], side_pos[1], side_angle], [side_pos[0], -side_pos[1], -side_angle]];

function rot(p, a) = [p[0] * cos(a) - p[1] * sin(a), p[0] * sin(a) + p[1] * cos(a)];
// pod-local [x, y, z] -> world [x, y] (tilt up about local y, then turn about z)
function tilt_x(l) = l[0] * cos(tilt) - l[2] * sin(tilt);
function pod_pt3(pod, l) = [pod[0], pod[1]] + rot([tilt_x(l), l[1]], pod[2]);
function pod_corners(pod) = [for (x = [-us_depth_v, 0], y = [-1, 1], z = [-1, 1])
    pod_pt3(pod, [x, y * us_half_v[0], z * us_half_v[1]])];
function pod_back(pod) = [for (y = [-1, 1], z = [-1, 1]) pod_pt3(pod, [-us_depth_v, y * us_half_v[0], z * us_half_v[1]])];
// In-place header slot corners, from the pod top up to the shelf top (the slot leans with the tilt)
function hdr_corners(pod) = [for (x = us_hdr_v, y = [-8, 8], z = [us_half_v[1], us_half_v[1] + shelf_t + 1])
    pod_pt3(pod, [x, y, z])];
function in_rect(p, r, m) = p[0] > r[0] - m && p[0] < r[2] + m && p[1] > r[1] - m && p[1] < r[3] + m;

all_corners = [for (p = pods) each pod_corners(p)];
front_x = max([for (c = all_corners) c[0]]) ;
max_y = max([for (c = all_corners) abs(c[1])]);

// ---------------------------------------------------------------- checks + echo
for (p = pods, c = pod_corners(p), r = foot_rects)
    assert(!(in_rect(c, r, 2)), "a sensor pod hits a front motor mount");
for (p = pods, c = hdr_corners(p)) assert(c[0] > L2 + 0.5, "a header slot is under the base (no room for the plugs)");
assert(max_y < W2 + wheel_gap - 8, "a side pod is too close to the wheel");
// pods must not overlap each other (centre pod vs side pod)
assert(min([for (c = pod_corners(pods[1])) c[1]]) > max([for (c = pod_corners(pods[0])) c[1]]) + 2,
       "side pod overlaps the centre pod");
// tilted pods must stay under the shelf
assert(us_half_v[1] * cos(tilt) <= us_half_v[1] && tilt >= 0, "pod top rises into the shelf (tilt must be >= 0)");

sensor_h = underside_h + pod_z;
echo(str("Front bracket: shelf ", shelf_t, " mm, pods ", 2 * us_half_v[0], " x ", 2 * us_half_v[1], " x ", us_depth_v,
         " mm (depth). Sensors 0 / +-", side_angle, " deg, tilted ", tilt, " deg up, centre ", sensor_h,
         " mm above the floor (beam centre ", sensor_h + 1000 * tan(tilt), " mm at 1 m), lowest point ",
         underside_h + pod_z - us_depth_v * sin(tilt) - us_half_v[1] * cos(tilt), " mm"));
echo(str("Front reaches x = ", front_x, " (base edge ", L2, ", wheels ", axle_x + wheel_d / 2, "); width +-", max_y,
         " (wheels from +-", W2 + wheel_gap, ")"));
echo(str("Screws: 4x M3 x 16 (sensor holes), camera 2x M3 x 20 through base + shelf; nut traps under the shelf"));

// ---------------------------------------------------------------- shapes
module pod_place(p) { translate([p[0], p[1], pod_z]) rotate([0, 0, p[2]]) rotate([0, -tilt, 0]) children(); }

module outline() {
    difference() {
        union() {
            for (p = pods) hull() for (c = pod_corners(p)) translate(c) square(0.01, center = true);
            hull() {
                for (h = concat(front_sensor_holes, camera_holes)) translate(h) circle(r = pad_r);
                for (p = pods) for (c = pod_back(p)) translate(c) square(0.01, center = true);
            }
        }
        for (r = foot_rects) translate([r[0] - 2, r[1] - 2]) square([r[2] - r[0] + 4, r[3] - r[1] + 4]);
    }
}

module grooves() {
    g = rib_t + 0.6;
    gh = rib_h + 0.5;
    for (y = ribs_along_x_at_y) translate([0, y - g / 2, -gh]) cube([L2 + 0.3, g, gh + 1]);
    translate([L2 - rib_t - 0.3, -W2, -gh]) cube([g, base_w, gh + 1]);
}

module bracket() {
    difference() {
        union() {
            translate([0, 0, -shelf_t]) linear_extrude(shelf_t) outline();
            // pods, joined to the shelf (the tilt lowers the pod back)
            for (p = pods) hull() {
                pod_place(p) us_pod_outer(clr);
                translate([0, 0, -shelf_t]) linear_extrude(1)
                    hull() for (c = pod_corners(p)) translate(c) square(0.01, center = true);
            }
        }
        grooves();
        // print pose has -Z up: teardrop tips point to -Z
        for (p = pods) pod_place(p) us_pod_cuts(clr, shelf_t + us_half_v[1] + 5, -1);
        for (h = concat(front_sensor_holes, camera_holes)) translate([h[0], h[1], -shelf_t - 1]) {
            cylinder(d = hole_d, h = shelf_t + 2);
            cylinder(d = nut_af / cos(30), h = nut_trap_h + 1, $fn = 6);   // 5.5 holds the nut (tolerance test 2)
        }
    }
}

module ghosts() {
    // base front strip, wheels, front motor bodies
    color("SteelBlue") translate([100, -W2, 0]) cube([L2 - 100, base_w, plate_t]);
    for (s = [-1, 1]) {
        translate([axle_x, s * (mm_plate_y + wheel_offset), -17.6])
            rotate([s > 0 ? -90 : 90, 0, 0]) cylinder(d = wheel_d, h = 40);
        translate([axle_x, s * (mm_plate_y - mm_plate_t), -17.6])
            rotate([s > 0 ? 90 : -90, 0, 0]) cylinder(d = 25, h = 67);
    }
}

if (print_pose) rotate([180, 0, 0]) bracket();
else {
    color("Orange") bracket();
    if (show_ghosts) %ghosts();
}

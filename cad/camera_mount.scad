// Camera mount (Kamerahalter) for the IMX219 board, low at the front centre.
//
// Same coordinates as cad/base_tile.scad: X = length, +X = FRONT, Y = left, Z = up,
// base top at z = 4.
//
// A foot on the base top at the camera holes (142, +-8); a carrier plate at the base
// front edge, tilted `tilt` deg down. The board sits on 4 bosses (M2 self-tapping) so the
// 15-pin connector on its back has room; the ribbon goes down and back through a slot in
// the plate, then along the base and up through the deck's front cable slot to the Pi
// (about 30 cm ribbon needed).
//   - 2x M3 x 20 from the top: foot + base + front sensor bracket shelf, nuts in the
//     bracket's traps (cad/sensor_bracket_front.scad). Without the bracket: M3 x 10 + nut.
//   - The front sensors hang under the base level, the camera sits above it: no blocking.
//
// Print (A1, PETG): print_pose = true (foot on the bed, as installed), no supports.

/* [Output] */
// Move the foot down onto z = 0 for printing
print_pose = false;
show_ghosts = true;

/* [Clearance] */
// M2 pilot hole for self-tapping screws into PETG (tolerance test pending)
m2_pilot_d = 1.7;
// M3 clearance hole
m3_d = 3.4;

/* [Camera] */
// Down tilt (deg), 0 = straight ahead
tilt = 10;
cam_board = [25, 24];          // width (Y) x height
cam_holes = [21, 12.5];        // hole spacing, width x height
// Top hole row below the board top edge, lens centre below the top edge
cam_hole_top = 2;
cam_lens_top = 9.5;
// Board bottom edge above the plate bottom (room for the ribbon bend)
cam_board_lift = 7;
boss_d = 4.5;
boss_h = 3.5;                  // gap behind the board for the connector
ribbon_slot = [19, 3.5];       // width x height, 15-pin ribbon is 16 mm wide

/* [Mount] */
foot = [18, 28, 3];            // x, y, thickness
plate_t = 3;
plate_margin = 2;
gusset_t = 2.5;
// Front edge of the carrier plate (base edge at x = 150)
plate_x = 150;

/* [Base (must match base_tile.scad)] */
base_top = 4;
camera_holes = [[142, -8], [142, 8]];
// Base underside above the floor (echo of motor_mount_jga25.scad)
underside_h = 60.1;

$fn = 40;

plate_w = cam_board[0] + 2 * plate_margin;
plate_h = cam_board_lift + cam_board[1] + plate_margin;
foot_x0 = plate_x - foot[0];
z0 = base_top + foot[2];

// lens centre in the plate frame (plate front face, z' up) -> world
lens_local = [boss_h + 1, 0, cam_board_lift + cam_board[1] - cam_lens_top];
function to_world(p) = [plate_x + p[0] * cos(tilt) + p[2] * sin(tilt), p[1], z0 - p[0] * sin(tilt) + p[2] * cos(tilt)];
lens = to_world(lens_local);

// View check: the lower edge of the picture must pass above the sensor bracket shelf
cam_vfov = 48;                 // IMX219 77 deg lens: about 62 x 48 deg
bracket_front = [175, 0];      // centre pod front, shelf top z (sensor_bracket_front.scad)
view_low = -(tilt + cam_vfov / 2);
z_at_bracket = lens[2] + (bracket_front[0] - lens[0]) * tan(view_low);
assert(z_at_bracket > bracket_front[1], "the sensor bracket shows in the bottom of the picture: less tilt or move the camera up");
echo(str("Lower picture edge passes the bracket front at z = ", z_at_bracket, " (shelf top z = ", bracket_front[1],
         "), floor visible from ", (lens[2] + underside_h) / tan(-view_low), " mm ahead of the lens"));

assert(camera_holes[0][0] > foot_x0 + 3 && camera_holes[0][0] < plate_x - plate_t - 3, "camera holes outside the foot");
echo(str("Camera: tilt ", tilt, " deg down, lens centre at x = ", lens[0], ", z = ", lens[2], " (",
         lens[2] + underside_h, " mm above the floor)"));
echo(str("Board ", cam_board, " on 4x M2 bosses ", cam_holes, ", ribbon slot ", ribbon_slot));

// plate frame: origin at the bottom of the plate front face, x forward (normal), z up the plate
module plate_frame() { translate([plate_x, 0, z0]) rotate([0, tilt, 0]) children(); }

function hole_pos() = [for (sy = [-1, 1], r = [0, 1])
    [sy * cam_holes[0] / 2, cam_board_lift + cam_board[1] - cam_hole_top - r * cam_holes[1]]];

module mount() {
    difference() {
        union() {
            // foot
            translate([foot_x0, -foot[1] / 2, base_top]) cube([foot[0], foot[1], foot[2]]);
            plate_frame() {
                translate([-plate_t, -plate_w / 2, 0]) cube([plate_t, plate_w, plate_h]);
                for (h = hole_pos()) translate([0, h[0], h[1]]) rotate([0, 90, 0]) cylinder(d = boss_d, h = boss_h);
            }
            // gussets: foot to plate back, at both sides
            for (s = [-1, 1]) hull() {
                translate([foot_x0, s * (plate_w / 2 - gusset_t / 2) - gusset_t / 2, base_top]) cube([1, gusset_t, foot[2]]);
                plate_frame() translate([-plate_t - 0.01, s * (plate_w / 2 - gusset_t / 2) - gusset_t / 2, 0])
                    cube([0.01, gusset_t, plate_h * 0.8]);
            }
            // closing the wedge between foot and tilted plate
            hull() {
                translate([plate_x - 1, -plate_w / 2, base_top]) cube([1, plate_w, foot[2]]);
                plate_frame() translate([-plate_t, -plate_w / 2, 0]) cube([plate_t, plate_w, 1]);
            }
        }
        // M3 holes in the foot
        for (h = camera_holes) translate([h[0], h[1], base_top - 1]) cylinder(d = m3_d, h = foot[2] + 2);
        plate_frame() {
            // M2 pilot holes through bosses and plate
            for (h = hole_pos()) translate([-plate_t - 1, h[0], h[1]]) rotate([0, 90, 0])
                cylinder(d = m2_pilot_d, h = plate_t + boss_h + 2);
            // ribbon slot just under the board bottom edge
            translate([-plate_t - 1, -ribbon_slot[0] / 2, cam_board_lift - ribbon_slot[1] - 0.5])
                cube([plate_t + 2, ribbon_slot[0], ribbon_slot[1]]);
        }
    }
}

if (print_pose) translate([0, 0, -base_top]) mount();
else color("Orange") mount();
if (show_ghosts && !print_pose) %plate_frame() {
    // camera board and lens
    translate([boss_h, -cam_board[0] / 2, cam_board_lift]) cube([1, cam_board[0], cam_board[1]]);
    translate([boss_h + 1, 0, lens_local[2]]) rotate([0, 90, 0]) cylinder(d = 8, h = 5);
}

// Camera mount (Kamerahalter) for the IMX219 board, low at the front centre.
//
// Same coordinates as cad/base_tile.scad: X = length, +X = FRONT, Y = left, Z = up,
// base top at z = 4.
//
// A foot on the base top at the camera holes (142, +-8); a carrier plate at the base
// front edge, tilted `tilt` deg down. The board snaps into a pocket, no screws:
//   - 2 back-stop rails behind the board's side edges (upper part, clear of the 15-pin
//     connector at the bottom of the board's back), leaving `back_gap` for the connector
//   - 2 side clips with a ramped lip over the board's front edge: press the board in
//     straight from the front until it clicks; spread the clips to take it out
//   - small ledges on the clips above and below the board (in the board's own plane, so
//     they do not block pushing it in) stop it sliding up or down
// The ribbon goes down and back through a slot in the plate, then along the base and up
// through the deck's front cable slot to the Pi (about 30 cm ribbon needed).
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
// Total clearance around the board in the pocket (tolerance test pending)
clr = 0.2;
// M3 clearance hole
m3_d = 3.4;

/* [Camera] */
// Down tilt (deg), 0 = straight ahead
tilt = 10;
cam_board = [25, 24];          // width (Y) x height
cam_board_t = 1.0;             // PCB thickness (measure)
// Lens centre below the board top edge
cam_lens_top = 9.5;
// Board bottom edge above the plate bottom (room for the ribbon bend)
cam_board_lift = 7;
back_gap = 3.5;                // board back to plate: room for the connector
connector_h = 6;               // keep the rails above this band at the board bottom
rail_w = 2;
clip_t = 1.2;                  // thin, so the clip flexes (PETG)
clip_lip = 0.6;                // lip over the board front edge
clip_lip_len = 1.5;            // ramp length
ledge_w = 2;
ledge_t = 1.2;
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
lens_local = [back_gap + cam_board_t, 0, cam_board_lift + cam_board[1] - cam_lens_top];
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
echo(str("Board ", cam_board, " x ", cam_board_t, " snaps in (2 clips, lip ", clip_lip, " mm), ", back_gap,
         " mm gap behind it, ribbon slot ", ribbon_slot));

// plate frame: origin at the bottom of the plate front face, x forward (normal), z up the plate
module plate_frame() { translate([plate_x, 0, z0]) rotate([0, tilt, 0]) children(); }

bw = cam_board[0] / 2 + clr / 2;       // pocket half width
bz = [cam_board_lift, cam_board_lift + cam_board[1] + clr];   // pocket bottom / top (z')
front = back_gap + cam_board_t + clr;  // board front face (x')
assert(bw + clip_t <= plate_w / 2, "clips stick out past the plate");
assert(bz[1] + ledge_t <= plate_h, "top ledge above the plate");
assert(cam_board_lift - ribbon_slot[1] - 0.5 > 0, "ribbon slot below the plate");

// snap pocket, in the plate frame
module pocket() {
    for (s = [-1, 1]) {
        // back-stop rail (upper part only, the connector sits at the bottom)
        translate([0, s > 0 ? bw - rail_w : -bw, bz[0] + connector_h]) cube([back_gap, rail_w, bz[1] - bz[0] - connector_h + ledge_t]);
        // clip wall
        translate([0, s > 0 ? bw : -bw - clip_t, bz[0] - ledge_t]) cube([front + clip_lip_len, clip_t, bz[1] - bz[0] + 2 * ledge_t]);
        // ramped lip (flat back face holds the board, ramp at the front)
        translate([0, 0, bz[0] - ledge_t]) linear_extrude(bz[1] - bz[0] + 2 * ledge_t)
            polygon([[front, s * bw], [front, s * (bw - clip_lip)], [front + clip_lip_len, s * bw]]);
        // ledges below and above the board, in the board plane
        for (z = [bz[0] - ledge_t, bz[1]])
            translate([back_gap, s > 0 ? bw - ledge_w : -bw, z]) cube([cam_board_t + clr, ledge_w, ledge_t]);
    }
}

module mount() {
    difference() {
        union() {
            // foot
            translate([foot_x0, -foot[1] / 2, base_top]) cube([foot[0], foot[1], foot[2]]);
            plate_frame() {
                translate([-plate_t, -plate_w / 2, 0]) cube([plate_t, plate_w, plate_h]);
                pocket();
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
    translate([back_gap, -cam_board[0] / 2, cam_board_lift]) cube([cam_board_t, cam_board[0], cam_board[1]]);
    translate([back_gap + cam_board_t, 0, lens_local[2]]) rotate([0, 90, 0]) cylinder(d = 8, h = 5);
}

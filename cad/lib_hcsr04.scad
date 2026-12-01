// Shared HC-SR04 pod (Sensorgehäuse) for sensor_bracket_front.scad and sensor_holder_rear.scad.
// Library only (use <lib_hcsr04.scad>), not a printed part on its own.
//
// Pod frame: origin at the pod FRONT face centre, beam along +X, Z up.
// The board sits upside down (pin header UP): the Dupont plugs then go up through a
// slot in the shelf above the pod instead of hanging towards the floor.
//
//   front block (us_blk deep): two bores for the transducers, cans 1 mm recessed
//   board slot behind it, then a snap lip (ramp from the back): push the board in from
//   behind until it clicks. The header slot runs back past the pod so the pins can
//   slide in with the board.

us_board = [45, 20];      // HC-SR04 board w x h
us_board_t = 1.6;
us_can_d = 16;            // transducer can diameter
us_can_pitch = 26;        // can centre distance
us_can_h = 12;            // can height above the board front
us_recess = 1;            // cans this far behind the pod front face
us_wall = 2.5;
us_lip = 0.6;             // snap lip, per side
us_lip_len = 1.2;
us_hdr_w = 16;            // header slot width (4 Dupont plugs = 10.2)

us_blk = us_can_h + us_recess;
us_slot = us_board_t + 0.4;
function us_depth() = us_blk + us_slot + us_lip_len;
function us_half(clr) = [us_board[0] / 2 + clr / 2 + us_wall, us_board[1] / 2 + clr / 2 + us_wall];
// Header slot (in place) spans pod x = us_hdr_x[0]..us_hdr_x[1]
us_hdr_x = [-us_blk - 5, -us_blk + 0.5];
// Extra slot length behind the pod for sliding the board in with the pins
us_hdr_slide = 6;

// Bore with a 45 deg tip (teardrop) pointing to `tip_dir` (+1 = local +Z, -1 = -Z):
// the tip must point UP in the print orientation.
module us_bore(d, len, tip_dir) {
    // rotate([0, 90, 0]) maps 2D +x to local -Z
    sgn = tip_dir > 0 ? -1 : 1;
    rotate([0, 90, 0]) linear_extrude(len, center = true)
        hull() {
            circle(d = d, $fn = 64);
            translate([sgn * d / 2 * sqrt(2), 0]) square(0.01, center = true);
        }
}

module us_pod_outer(clr) {
    h = us_half(clr);
    translate([-us_depth(), -h[0], -h[1]]) cube([us_depth(), 2 * h[0], 2 * h[1]]);
}

// header_up_len: how far the header slot reaches up (through the shelf)
// tip_dir: teardrop tip direction for the bores, see us_bore()
module us_pod_cuts(clr, header_up_len, tip_dir) {
    bw = us_board[0] / 2 + clr / 2;
    bh = us_board[1] / 2 + clr / 2;
    // transducer bores through the front block
    for (s = [-1, 1]) translate([-us_blk / 2, s * us_can_pitch / 2, 0])
        us_bore(us_can_d + clr, us_blk + 2, tip_dir);
    // board slot
    translate([-us_blk - us_slot, -bw, -bh]) cube([us_slot + 0.01, 2 * bw, 2 * bh]);
    // snap lip: opening ramps from full size at the back face down to (full - lip)
    hull() {
        translate([-us_depth() - 0.5, -bw, -bh]) cube([0.51, 2 * bw, 2 * bh]);
        translate([-us_blk - us_slot - 0.01, -bw + us_lip, -bh + us_lip])
            cube([0.01, 2 * (bw - us_lip), 2 * (bh - us_lip)]);
    }
    // header slot: up through the top wall and the shelf, open to the back
    translate([-us_depth() - us_hdr_slide, -us_hdr_w / 2, bh - 1])
        cube([us_depth() + us_hdr_slide + us_hdr_x[1], us_hdr_w, header_up_len]);
}

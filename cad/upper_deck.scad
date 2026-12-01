// Upper deck (Oberdeck) on 4 printed standoffs (Abstandshalter)
//
// Same coordinates as cad/base_tile.scad: X = length, +X = FRONT, Y = left, Z = up,
// base top at z = 4. The turning centre (Drehpunkt) of the skid-steer robot is x = 0, y = 0
// (middle between the 4 wheels).
//
//   Standoffs at the base's deck holes (x = -130 / 40, y = +-60), standoff_h high.
//   Each standoff has a through hole and a side nut slot at both ends:
//     bottom: M3 x 20 from under the base (4 mm plate + 16 mm into the standoff)
//     top:    M3 x 20 from the deck top (4 mm deck + 16 mm), M3 x 25 also fits
//   The deck ends before the arm zone (x >= 52 stays free for the phase 7 arm).
//   Raspberry Pi 2 (58 x 49, M2.5 nylon standoffs), ports facing back.
//   MPU-6050 (GY-521) on the turning centre, so turning gives no sideways acceleration.
//   MAX98357A: no mounting holes on most boards -> 1 zip tie + double-sided tape.
//   40 mm speaker under the deck, facing up through the grille, held by a ring + zip tie.
//   Cable slots: camera ribbon (front), Pi GPIO side, Pi power side, 2 for sensor/motor wires.
//   Same 20 mm M3 grid as the base where nothing else is.
//
// Print (A1, PETG): part = "deck", print_pose = true (top face on the bed, speaker ring up);
//   part = "standoffs": 4 standoffs standing. No supports.

/* [Output] */
// "deck", "standoffs" or "both" (assembled preview)
part = "both";
print_pose = false;
show_ghosts = true;

/* [Clearance] */
// Total clearance (holes, speaker ring, nut slots); tolerance test pending
clr = 0.2;

/* [Deck] */
deck_x = [-146, 50];
deck_w = 170;
deck_t = 4;
corner_r = 6;
grid = 20;
grid_hole_d = 3.4;
grid_keepout = 6;

/* [Standoffs] */
standoff_h = 60;
standoff_d = 12;
screw_len = 20;
nut_af = 5.5;
nut_h = 2.4;

/* [Raspberry Pi 2] */
pi_board = [85, 56];
pi_holes = [58, 49];
pi_hole_d = 2.7;              // M2.5 nylon screw
// x of the port end (USB/Ethernet, facing back) and board centre y
pi_ports_x = -144;
pi_center_y = 0;
// hole pattern sits 3.5 mm from the SD-card end
pi_hole_edge = 3.5;

/* [MPU-6050 GY-521] */
mpu_center = [0, 0];
mpu_board = [16, 21];          // x, y
mpu_hole_pitch = 15.24;
mpu_hole_x = 5.5;              // hole row from the board centre (towards the front)
mpu_hole_d = 2.7;

/* [Audio] */
amp_center = [-25, -45];
amp_board = [17.8, 19.3];      // MAX98357A x, y (measure yours)
speaker_center = [-25, 50];
speaker_d = 40;
speaker_ring_h = 5;
speaker_ring_wall = 2;
grille_d = 3;
grille_pitch = 5;
grille_r = 16;
tie_slot = [2.2, 5];           // zip tie slot (x, y)

/* [Cable slots: [x, y, size x, size y]] */
cable_slots = [
    [42, 0, 5, 22],            // camera ribbon (16 mm)
    [-100, 42, 30, 8],         // Pi GPIO side: sensor + motor driver wires
    [-100, -42, 30, 8],        // Pi power side: micro-USB from the power bank
    [15, 40, 8, 20],           // front wires (sensors, amp, mic)
    [15, -40, 8, 20]];

/* [Base (must match base_tile.scad)] */
base_top = 4;
base_plate_t = 4;
deck_standoffs = [[-130, -60], [-130, 60], [40, -60], [40, 60]];
arm_zone_x0 = 52;
base_l = 300;
base_w = 250;
// Base underside above the floor (echo of motor_mount_jga25.scad)
underside_h = 60.1;

$fn = 40;

// ---------------------------------------------------------------- derived
deck_z = base_top + standoff_h;          // deck underside
D2 = deck_w / 2;
pi_sd_x = pi_ports_x + pi_board[0];
pi_hole_list = [for (x = [pi_sd_x - pi_hole_edge, pi_sd_x - pi_hole_edge - pi_holes[0]], s = [-1, 1])
    [x, pi_center_y + s * pi_holes[1] / 2]];
mpu_holes = [for (s = [-1, 1]) mpu_center + [mpu_hole_x, s * mpu_hole_pitch / 2]];
speaker_ring_r = (speaker_d + clr) / 2 + speaker_ring_wall;
speaker_ties = [for (s = [-1, 1]) speaker_center + [s * (speaker_ring_r + 1.5), 0]];
amp_ties = [for (s = [-1, 1]) amp_center + [s * (amp_board[0] / 2 + 2), 0]];
grille = [for (i = [-5 : 5], j = [-5 : 5]) let(p = [i * grille_pitch + (j % 2) * grille_pitch / 2, j * grille_pitch * sin(60)])
    if (norm(p) <= grille_r - grille_d / 2) speaker_center + p];

function rect_c(c, s) = [c[0] - s[0] / 2, c[1] - s[1] / 2, c[0] + s[0] / 2, c[1] + s[1] / 2];
keepout_rects = concat(
    [rect_c(speaker_center, [2 * speaker_ring_r + 6, 2 * speaker_ring_r])],
    [rect_c(amp_center, amp_board + [8, 0])],
    [rect_c(mpu_center, mpu_board)],
    [for (c = cable_slots) rect_c([c[0], c[1]], [c[2], c[3]])]);
keepout_points = concat(deck_standoffs, pi_hole_list, mpu_holes);
function near_rect(p, r, m) = p[0] > r[0] - m && p[0] < r[2] + m && p[1] > r[1] - m && p[1] < r[3] + m;
function free(p) =
    len([for (r = keepout_rects) if (near_rect(p, r, grid_keepout - grid_hole_d / 2)) 1]) == 0 &&
    len([for (q = keepout_points) if (norm(p - q) < grid_keepout + 2) 1]) == 0;
// Same grid as the base: x = -140 + 20 k, y = -110 + 20 k
grid_holes = [for (x = [-base_l / 2 + grid / 2 : grid : deck_x[1] - 6], y = [-base_w / 2 + grid / 2 + 5 : grid : D2 - 6])
    if (x > deck_x[0] + 6 && y > -D2 + 6 && free([x, y])) [x, y]];

// ---------------------------------------------------------------- checks + echo
assert(deck_x[1] < arm_zone_x0, "deck runs into the arm zone");
assert(deck_x[1] - deck_x[0] <= 256 && deck_w <= 256, "deck does not fit the A1 bed");
for (s = deck_standoffs) assert(s[0] > deck_x[0] + standoff_d / 2 && s[0] < deck_x[1] - standoff_d / 2 &&
                                abs(s[1]) < D2 - standoff_d / 2, "a standoff is off the deck");
assert(pi_ports_x >= deck_x[0] - 2 && abs(pi_center_y) + pi_board[1] / 2 < D2, "Pi does not fit the deck");
assert(pi_sd_x < speaker_center[0] - speaker_ring_r - 4, "Pi overlaps the speaker");
for (s = deck_standoffs) assert(norm(s - speaker_center) > speaker_ring_r + standoff_d / 2 + 2, "speaker hits a standoff");
nut_top = screw_len - base_plate_t - 1.5;   // screw tip passes the nut by >= 1.5 mm
assert(nut_top + 2 < standoff_h / 2, "standoff too short for the nut slots");

echo(str("Deck ", deck_x[1] - deck_x[0], " x ", deck_w, " x ", deck_t, " mm, x ", deck_x[0], "..", deck_x[1],
         " (arm zone from ", arm_zone_x0, "), underside at z = ", deck_z, " (", deck_z + underside_h,
         " mm above the floor)"));
echo(str("Standoffs: ", standoff_h, " mm, d ", standoff_d, ", M3 x ", screw_len, " both ends, nut slots ",
         nut_top - nut_h - 0.3, "..", nut_top, " mm from each end"));
echo(str("Pi 2: board x ", pi_ports_x, "..", pi_sd_x, ", holes ", pi_hole_list));
echo(str("MPU-6050 board centre ", mpu_center, " = ", norm(mpu_center), " mm from the turning centre; holes ", mpu_holes));
echo(str("Speaker at ", speaker_center, ", ", len(grille), " grille holes; amp at ", amp_center,
         "; grid holes: ", len(grid_holes)));

// ---------------------------------------------------------------- shapes
module rounded_slot(size) {
    r = min(size) / 2;
    hull() for (s = [-1, 1])
        translate(size[0] >= size[1] ? [s * (size[0] / 2 - r), 0] : [0, s * (size[1] / 2 - r)]) circle(r = r);
}

module deck() {
    difference() {
        union() {
            translate([0, 0, deck_z]) linear_extrude(deck_t) hull()
                for (x = [deck_x[0] + corner_r, deck_x[1] - corner_r], y = [-D2 + corner_r, D2 - corner_r])
                    translate([x, y]) circle(r = corner_r);
            // speaker ring under the deck
            translate([speaker_center[0], speaker_center[1], deck_z - speaker_ring_h])
                cylinder(r = speaker_ring_r, h = speaker_ring_h + 0.01, $fn = 96);
        }
        zb = deck_z - speaker_ring_h - 1;
        ht = deck_t + speaker_ring_h + 2;
        translate([speaker_center[0], speaker_center[1], zb]) cylinder(d = speaker_d + clr, h = speaker_ring_h + 1, $fn = 96);
        for (p = grille) translate([p[0], p[1], zb]) cylinder(d = grille_d, h = ht, $fn = 16);
        for (p = concat(speaker_ties, amp_ties)) translate([p[0], p[1], zb]) linear_extrude(ht) rounded_slot(tie_slot);
        for (p = deck_standoffs) translate([p[0], p[1], zb]) cylinder(d = 3.2 + clr, h = ht);
        for (p = concat(pi_hole_list, mpu_holes)) translate([p[0], p[1], zb]) cylinder(d = pi_hole_d, h = ht, $fn = 20);
        for (c = cable_slots) translate([c[0], c[1], zb]) linear_extrude(ht) rounded_slot([c[2], c[3]]);
        for (p = grid_holes) translate([p[0], p[1], zb]) cylinder(d = grid_hole_d, h = ht, $fn = 20);
        // outlines engraved 0.4 mm on the top: Pi, MPU, amp
        translate([0, 0, deck_z + deck_t - 0.4]) linear_extrude(1) {
            outline_rect(rect_c([pi_ports_x + pi_board[0] / 2, pi_center_y], pi_board));
            outline_rect(rect_c(mpu_center, mpu_board));
            outline_rect(rect_c(amp_center, amp_board));
        }
    }
}

module outline_rect(r) {
    difference() {
        translate([r[0], r[1]]) square([r[2] - r[0], r[3] - r[1]]);
        translate([r[0] + 0.8, r[1] + 0.8]) square([r[2] - r[0] - 1.6, r[3] - r[1] - 1.6]);
    }
}

module nut_slot(z_top) {
    d = (nut_af + clr) / cos(30);
    translate([0, 0, z_top - nut_h - 0.3]) hull() {
        cylinder(d = d, h = nut_h + 0.3, $fn = 6);
        translate([standoff_d, 0, 0]) cylinder(d = d, h = nut_h + 0.3, $fn = 6);
    }
}

module standoff() {
    difference() {
        cylinder(d = standoff_d, h = standoff_h, $fn = 48);
        translate([0, 0, -1]) cylinder(d = 3.2 + clr, h = standoff_h + 2);
        nut_slot(nut_top);                                    // bottom screw
        nut_slot(standoff_h - (screw_len - deck_t - 1.5) + nut_h + 0.3);   // top screw
        // chamfers so the ends sit flat
        for (z = [0, standoff_h]) translate([0, 0, z]) cylinder(d1 = 3.2 + clr + 1.6, d2 = 3.2 + clr, h = 0.8, center = true);
    }
}

module ghosts() {
    color("SteelBlue") translate([-base_l / 2, -base_w / 2, 0]) cube([base_l, base_w, base_top]);
    color("Green") translate([pi_ports_x, pi_center_y - pi_board[1] / 2, deck_z + deck_t + 5]) cube([pi_board[0], pi_board[1], 1.6]);
    color("Purple") translate([mpu_center[0] - mpu_board[0] / 2, mpu_center[1] - mpu_board[1] / 2, deck_z + deck_t + 3])
        cube([mpu_board[0], mpu_board[1], 1.6]);
    color("Black") translate([speaker_center[0], speaker_center[1], deck_z - speaker_ring_h]) cylinder(d = speaker_d, h = 5);
}

if (part == "deck") {
    if (print_pose) translate([0, 0, deck_z + deck_t]) rotate([180, 0, 0]) deck();
    else deck();
} else if (part == "standoffs") {
    for (i = [0 : 3]) translate([i * (standoff_d + 6), 0, 0]) standoff();
} else {
    color("Orange") deck();
    for (s = deck_standoffs) color("Gold") translate([s[0], s[1], base_top]) standoff();
    if (show_ghosts) %ghosts();
}

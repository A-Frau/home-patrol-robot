// Chassis base (Grundplatte) 300 x 250 mm in 2 bolted tiles
// Home Patrol Robot: 4x JGA25-370 hanging under the base, 85 mm wheels.
//
// Coordinates (top view): X = length, +X = FRONT. Y = width, +Y = left. Z = up.
// Base top surface at z = plate_t, underside at z = 0, ribs hang below z = 0.
//
// The 2 tiles (seam at x = 0, across the short side, away from the motors):
//   tile A (rear):  x = -150 .. +lap   full-thickness plate. Its front strip (x 0..lap)
//                   lies ON TOP of tile B's shelf. Top surface stays flush.
//   tile B (front): x = lap .. 150     plate, plus a shelf (x 0..lap) and a band
//                   (x lap..2*lap) one plate thickness deep under it.
//   Overlap joint: the grid row at x = lap/2 goes through both tiles: M3 x 12 + washer + nyloc nut.
//
// Print (Bambu A1, PETG): set part = "A" or "B" and print_pose = true (top face down on the bed,
//   ribs up, smooth top). Tile B: its shelf (x 0..lap) hangs one plate thickness above the bed
//   -> enable supports "on build plate only" (tree), or paint support under the shelf only.
//   0.2 mm layers, 3 walls, 15-20 % gyroid. Tile A is 170 x 250, tile B 150+ x 250: both fit
//   the 256 x 256 bed, but use no brim on the 250 mm side.
//
// Layout and the other parts:
//   motor mounts: cad/motor_mount_jga25.scad, hanging under the base, shaft pointing outward
//   arm zone (phase 7): front centre, 80 x 80, thicker pad, 4 heat-set inserts, servo cable slot
//   upper deck: 4 standoffs, behind the arm zone (deck must end before arm_zone_x0)
//   AA box + power bank: middle, each held by 2 Velcro straps (Klettband) through slots
//   cover: 6 x 3 mm magnet pockets along all 4 edges (from the top)

/* [Output] */
// "A" = rear tile, "B" = front tile, "both" = assembled preview
part = "both";
// Flip the tile top face down for printing (ribs up)
print_pose = false;
// Show the motors/wheels/AA box/power bank as ghosts in the preview
show_ghosts = true;

/* [Base] */
base_l = 300;     // along X
base_w = 250;     // along Y
plate_t = 4;
// Overlap of the joint (tile A over tile B's shelf)
lap = 20;
// Gap at the vertical joint faces
joint_gap = 0.3;
rib_h = 6;        // below the plate underside
rib_t = 2.4;
// Ribs along X at these Y, ribs along Y at these X (plus a perimeter rib)
ribs_along_x_at_y = [-40, 0, 40];
ribs_along_y_at_x = [-60, 60];

/* [Hole grid] */
grid = 20;
grid_hole_d = 3.4;
// Keep grid holes this far from other features (centre to edge)
grid_keepout = 6;

/* [Motors and wheels] */
// Axle distance from the centre, lengthwise
axle_x = 117.5;
wheel_d = 85;
// Wheel width (measure)
wheel_w = 40;
// Gap between the base side and the inner face of the wheel
wheel_gap = 6;
// From the motor mount face plate outer surface to the inner face of the wheel:
// coupling hub + flange + adapter disc (measure after assembling one wheel)
wheel_offset = 17;
// Must match cad/motor_mount_jga25.scad
mm_plate_t = 3.5;
mm_cradle_len = 38;
mm_foot_w = 50;
mm_grid = 20;
mm_hole_d = 3.4;
// Mount holes are slots along Y: the mount can slide this far in/out (+-) to set the
// wheel position if wheel_offset differs from the value above
mm_adjust_y = 5;
// Cable hole next to each motor mount (slot, long side along Y)
cable_hole = [8, 16];
cable_hole_x = 84;    // |x|
cable_hole_y = 95;    // |y|

/* [Upper deck] */
// Standoff holes (M3). Deck must stay behind the arm zone.
deck_standoffs = [[-130, -60], [-130, 60], [40, -60], [40, 60]];
standoff_hole_d = 3.4;

/* [Batteries (Velcro straps)] */
// Footprints [x, y] and centres; measure yours
aa_box_size = [80, 60];
aa_box_center = [-50, -40];
powerbank_size = [100, 65];
powerbank_center = [-50, 42];
strap_w = 20;
slot_len = 22;
slot_w = 3;
// Strap positions relative to the item centre (along X)
strap_offsets = [-30, 30];
// Slot distance from the item edge
slot_margin = 4;
// Channel under the ribs where a strap crosses them
strap_channel_h = 2.5;

/* [Sensors and camera] */
front_sensor_holes = [[142, -60], [142, -20], [142, 20], [142, 60]];
camera_holes = [[142, -8], [142, 8]];
rear_sensor_holes = [[-142, -12], [-142, 12]];
bracket_hole_d = 3.4;

/* [Arm zone (phase 7)] */
arm_zone = [80, 80];
// Start of the arm zone (behind the sensor bracket strip)
arm_zone_x0 = 52;
arm_pad_t = 8;               // total thickness in the arm zone
insert_square = 40;
insert_hole_d = 4.0;         // M3 heat-set insert (check your inserts: 4.0-4.2)
insert_depth = 6;
arm_cable_slot = [24, 12];   // [x, y], 4 servo plugs

/* [Cover magnets] */
magnet_d = 6;
magnet_h = 3;
magnet_clr = 0.2;
magnet_inset = 6;            // pocket centre from the edge
magnets_long_x = [-135, -81, -27, 27, 81, 135];
magnets_short_y = [-90, -30, 30, 90];

$fn = 40;
eps = 0.01;

// ---------------------------------------------------------------- derived
L2 = base_l / 2;
W2 = base_w / 2;
mm_foot_len = mm_plate_t + mm_cradle_len;
// Face plate outer surface |y|
mm_plate_y = W2 + wheel_gap - wheel_offset;
// Foot hole distances from the face plate outer surface (same formula as the mount)
mm_hole_in = [mm_foot_len / 2 - mm_grid / 2, mm_foot_len / 2 + mm_grid / 2];
corners = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
arm_center = [arm_zone_x0 + arm_zone[0] / 2, 0];
arm_inserts = [for (sx = [-1, 1], sy = [-1, 1]) arm_center + [sx, sy] * insert_square / 2];
magnets = concat(
    [for (x = magnets_long_x, s = [-1, 1]) [x, s * (W2 - magnet_inset)]],
    [for (y = magnets_short_y, s = [-1, 1]) [s * (L2 - magnet_inset), y]]);

function motor_holes() = [for (c = corners, i = mm_hole_in, d = [-1, 1])
    [c[0] * axle_x + d * mm_grid / 2, c[1] * (mm_plate_y - i)]];
// Foot footprint [x0, y0, x1, y1] per corner
// (widened by mm_adjust_y on both sides: covers every slot position)
function foot_rect(c) = let(
        y_out = c[1] * (mm_plate_y + mm_adjust_y), y_in = c[1] * (mm_plate_y - mm_foot_len - mm_adjust_y))
    [c[0] * axle_x - mm_foot_w / 2, min(y_out, y_in), c[0] * axle_x + mm_foot_w / 2, max(y_out, y_in)];

// Velcro slots: [centre x, centre y], long side along X (straps run along Y under the plate)
function item_slots(size, center) = [for (o = strap_offsets, s = [-1, 1])
    [center[0] + o, center[1] + s * (size[1] / 2 + slot_margin)]];
function item_straps(size, center) = [for (o = strap_offsets)
    [center[0] + o, center[1] - size[1] / 2 - slot_margin, center[1] + size[1] / 2 + slot_margin]];
slots = concat(item_slots(aa_box_size, aa_box_center), item_slots(powerbank_size, powerbank_center));
straps = concat(item_straps(aa_box_size, aa_box_center), item_straps(powerbank_size, powerbank_center));

cable_holes = [for (c = corners) [c[0] * cable_hole_x, c[1] * cable_hole_y]];

// Keep-out rectangles [x0, y0, x1, y1] for the grid
keepout_rects = concat(
    [for (c = corners) foot_rect(c)],
    [[arm_zone_x0, -arm_zone[1] / 2, arm_zone_x0 + arm_zone[0], arm_zone[1] / 2]],
    [for (s = slots) [s[0] - slot_len / 2, s[1] - slot_w / 2, s[0] + slot_len / 2, s[1] + slot_w / 2]],
    [for (h = cable_holes) [h[0] - cable_hole[0] / 2, h[1] - cable_hole[1] / 2,
                            h[0] + cable_hole[0] / 2, h[1] + cable_hole[1] / 2]]);
keepout_points = concat(deck_standoffs, front_sensor_holes, camera_holes, rear_sensor_holes, magnets);

function near_rect(p, r, m) = p[0] > r[0] - m && p[0] < r[2] + m && p[1] > r[1] - m && p[1] < r[3] + m;
function free(p) =
    len([for (r = keepout_rects) if (near_rect(p, r, grid_keepout - grid_hole_d / 2)) 1]) == 0 &&
    len([for (q = keepout_points) if (norm(p - q) < grid_keepout + 2) 1]) == 0;
grid_holes = [for (x = [-L2 + grid / 2 : grid : L2 - grid / 2],
                   y = [-W2 + grid / 2 + 5 : grid : W2 - grid / 2 - 5]) if (free([x, y])) [x, y]];

// ---------------------------------------------------------------- checks + echo
tile_a_len = L2 + lap;
tile_b_len = L2;
assert(tile_a_len <= 256 && base_w <= 256, "tile A does not fit the A1 bed");
assert(arm_zone_x0 + arm_zone[0] <= front_sensor_holes[0][0] - 5, "arm zone runs into the sensor bracket");
// Cable slots and Velcro slots must stay clear of the motor feet over the whole adjustment range
function rects_overlap(a, b, m) = a[0] < b[2] + m && a[2] > b[0] - m && a[1] < b[3] + m && a[3] > b[1] - m;
function centred_rect(p, size) = [p[0] - size[0] / 2, p[1] - size[1] / 2, p[0] + size[0] / 2, p[1] + size[1] / 2];
for (c = corners, h = cable_holes)
    assert(!rects_overlap(centred_rect(h, cable_hole), foot_rect(c), 2), "a cable slot is within 2 mm of a motor mount foot");
for (c = corners, sl = slots)
    assert(!rects_overlap(centred_rect(sl, [slot_len, slot_w]), foot_rect(c), 1), "a Velcro slot overlaps a motor mount foot");
assert(mm_plate_y + mm_adjust_y < W2 - rib_t, "motor mount slides into the perimeter rib");
for (s = deck_standoffs) assert(s[0] < arm_zone_x0 - 5, "a deck standoff is inside the arm zone");

echo(str("Base ", base_l, " x ", base_w, " x ", plate_t, " mm, ribs ", rib_h, " mm deep"));
echo(str("Tile A (rear): ", tile_a_len, " x ", base_w, " mm; tile B (front): ", tile_b_len, " x ", base_w,
         " mm (+ shelf under tile A). A1 bed 256 x 256."));
echo(str("Joint: overlap ", lap, " mm, bolts on the grid row at x = ", grid / 2));
echo(str("Wheelbase (Radstand): ", 2 * axle_x, " mm"));
echo(str("Track (Spurweite, wheel centres): ", 2 * (mm_plate_y + wheel_offset + wheel_w / 2), " mm"));
echo(str("Overall: ", 2 * axle_x + wheel_d, " (wheels) / ", base_l, " (base) x ",
         2 * (W2 + wheel_gap + wheel_w), " mm"));
echo(str("Motor mount face plate at |y| = ", mm_plate_y, ", foot holes at |y| = ", mm_plate_y - mm_hole_in[0],
         " / ", mm_plate_y - mm_hole_in[1], ", |x| = ", axle_x - mm_grid / 2, " / ", axle_x + mm_grid / 2,
         "; slots +-", mm_adjust_y, " mm in y (wheel_offset ", wheel_offset - mm_adjust_y, "..", wheel_offset + mm_adjust_y,
         " mm keeps the ", wheel_gap, " mm wheel gap)"));
echo(str("Arm zone: x ", arm_zone_x0, "..", arm_zone_x0 + arm_zone[0], ", y +-", arm_zone[1] / 2,
         ", pad ", arm_pad_t, " mm, inserts on ", insert_square, " mm square"));
echo(str("Grid holes: ", len(grid_holes), ", magnet pockets: ", len(magnets)));

// ---------------------------------------------------------------- shapes
module rounded_slot(size) {   // size [x, y], centred
    hull() {
        r = min(size) / 2;
        if (size[0] >= size[1]) {
            for (s = [-1, 1]) translate([s * (size[0] / 2 - r), 0]) circle(r = r);
        } else {
            for (s = [-1, 1]) translate([0, s * (size[1] / 2 - r)]) circle(r = r);
        }
    }
}

module rect_xy(r, z0, h) {    // r = [x0, y0, x1, y1]
    translate([r[0], r[1], z0]) cube([r[2] - r[0], r[3] - r[1], h]);
}

// All ribs (whole base), cut later per tile
module ribs_all() {
    difference() {
        union() {
            for (y = ribs_along_x_at_y) rect_xy([-L2, y - rib_t / 2, L2, y + rib_t / 2], -rib_h, rib_h + eps);
            for (x = ribs_along_y_at_x) rect_xy([x - rib_t / 2, -W2, x + rib_t / 2, W2], -rib_h, rib_h + eps);
            // perimeter
            difference() {
                rect_xy([-L2, -W2, L2, W2], -rib_h, rib_h + eps);
                rect_xy([-L2 + rib_t, -W2 + rib_t, L2 - rib_t, W2 - rib_t], -rib_h - 1, rib_h + 2);
            }
        }
        // channels where Velcro straps pass under the ribs
        for (s = straps)
            rect_xy([s[0] - strap_w / 2 - 1, s[1], s[0] + strap_w / 2 + 1, s[2]], -strap_channel_h, strap_channel_h + 1);
        // keep the motor feet flat
        for (c = corners) rect_xy(foot_rect(c), -rib_h - 1, rib_h + 1);
    }
}

module arm_pad() {
    rect_xy([arm_zone_x0, -arm_zone[1] / 2, arm_zone_x0 + arm_zone[0], arm_zone[1] / 2],
            plate_t - arm_pad_t, arm_pad_t);
}

// Through holes and pockets, cut from both tiles
module holes() {
    zb = -rib_h - 1;
    ht = rib_h + arm_pad_t + plate_t + 2;
    for (p = grid_holes) translate([p[0], p[1], zb]) cylinder(d = grid_hole_d, h = ht);
    for (p = motor_holes())
        translate([p[0], p[1], zb]) linear_extrude(ht) rounded_slot([mm_hole_d, mm_hole_d + 2 * mm_adjust_y]);
    for (p = deck_standoffs) translate([p[0], p[1], zb]) cylinder(d = standoff_hole_d, h = ht);
    for (p = concat(front_sensor_holes, camera_holes, rear_sensor_holes))
        translate([p[0], p[1], zb]) cylinder(d = bracket_hole_d, h = ht);
    for (s = slots) translate([s[0], s[1], zb]) linear_extrude(ht) rounded_slot([slot_len, slot_w]);
    for (h = cable_holes) translate([h[0], h[1], zb]) linear_extrude(ht) rounded_slot(cable_hole);
    translate([arm_center[0], arm_center[1], zb]) linear_extrude(ht) rounded_slot(arm_cable_slot);
    // blind from the top
    for (p = arm_inserts) translate([p[0], p[1], plate_t - insert_depth]) cylinder(d = insert_hole_d, h = insert_depth + 1);
    for (p = magnets)
        translate([p[0], p[1], plate_t - magnet_h - 0.2]) cylinder(d = magnet_d + magnet_clr, h = magnet_h + 1);
}

module tile_a() {
    difference() {
        union() {
            rect_xy([-L2, -W2, lap - joint_gap / 2, W2], 0, plate_t);
            intersection() {
                ribs_all();
                rect_xy([-L2 - 1, -W2 - 1, -joint_gap / 2, W2 + 1], -rib_h - 1, rib_h + 1);
            }
        }
        holes();
    }
}

module tile_b() {
    difference() {
        union() {
            rect_xy([lap + joint_gap / 2, -W2, L2, W2], 0, plate_t);
            // shelf under tile A + band under its own plate
            rect_xy([joint_gap / 2, -W2, 2 * lap, W2], -plate_t, plate_t + eps);
            intersection() {
                ribs_all();
                rect_xy([lap, -W2 - 1, L2 + 1, W2 + 1], -rib_h - 1, rib_h + 1);
            }
            arm_pad();
        }
        holes();
    }
}

module ghosts() {
    // motors, wheels
    for (c = corners) {
        ax = c[0] * axle_x;
        axle_z = -(4 + 1 + 12.6);   // motor axis below the underside (see motor_mount_jga25.scad)
        y_face = c[1] * mm_plate_y;
        translate([ax, 0, axle_z]) {
            // motor body, from the face plate inward
            translate([0, y_face - c[1] * mm_plate_t, 0])
                rotate([c[1] > 0 ? 90 : -90, 0, 0]) cylinder(d = 25, h = 67);
            // wheel
            translate([0, c[1] * (mm_plate_y + wheel_offset), 0])
                rotate([c[1] > 0 ? -90 : 90, 0, 0]) cylinder(d = wheel_d, h = wheel_w);
        }
    }
    color("orange") translate([aa_box_center[0] - aa_box_size[0] / 2, aa_box_center[1] - aa_box_size[1] / 2, plate_t])
        cube([aa_box_size[0], aa_box_size[1], 30]);
    color("gray") translate([powerbank_center[0] - powerbank_size[0] / 2, powerbank_center[1] - powerbank_size[1] / 2, plate_t])
        cube([powerbank_size[0], powerbank_size[1], 20]);
}

module pose(flip) {
    if (flip) translate([0, 0, plate_t]) rotate([180, 0, 0]) children();   // top face on z = 0
    else children();
}

// ---------------------------------------------------------------- output
if (part == "A") pose(print_pose) tile_a();
else if (part == "B") pose(print_pose) tile_b();
else {
    color("SteelBlue") tile_a();
    color("LightSteelBlue") tile_b();
    if (show_ghosts) %ghosts();
}

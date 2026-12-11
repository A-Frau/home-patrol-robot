// Tolerance test 2 (Toleranztest 2) for the Bambu A1 + PETG
// Covers what tolerance_test.scad does not: M3 nut pockets, M3 heat-set insert holes, 6x3 magnet pockets.
//
//   row 1: hex nut pockets 5.5 / 5.7 / 5.9 across flats, 4.2 deep, M3 hole through the roof
//          (5.7 = what the parts use now: nut_af 5.5 + clr 0.2)
//   row 2: heat-set insert holes 3.8 / 4.0 / 4.2, 6 deep, blind (base_tile uses 4.0)
//   row 3: magnet pockets 6.0 / 6.2 / 6.4, 3.2 deep, blind (base_tile uses 6.2)
//
// Pockets open onto the build plate, like in the real parts (base tiles print top face down,
// the wheel adapter nut pocket faces the bed). Labels are engraved on the top.
// Print as modelled, no supports, 0.2 mm layers, same PETG and settings as the real parts.

nut_sizes = [5.5, 5.7, 5.9];
insert_sizes = [3.8, 4.0, 4.2];
magnet_sizes = [6.0, 6.2, 6.4];

nut_depth = 4.2;
insert_depth = 6;
magnet_depth = 3.2;
m3_through = 3.4;

pitch = 17;
strip_w = 13;
band = 7;              // label band between strips
base_t = 1.6;          // thin web joining the strips
label_size = 3;
label_depth = 0.6;
$fn = 96;

W = 3 * pitch;
rows = [
    // [y0, height, kind, sizes]
    [0, 6.5, "nut", nut_sizes],
    [strip_w + band, 8, "insert", insert_sizes],
    [2 * (strip_w + band), 5, "magnet", magnet_sizes],
];
L = 3 * strip_w + 3 * band;

function fmt(v) = str(v, v == floor(v) ? ".0" : "");

difference() {
    union() {
        cube([W, L, base_t]);
        for (r = rows) translate([0, r[0], 0]) cube([W, strip_w, r[1]]);
    }
    for (r = rows, i = [0 : 2]) {
        x = pitch * (i + 0.5);
        y = r[0] + strip_w / 2;
        s = r[3][i];
        if (r[2] == "nut") {
            translate([x, y, -0.01]) rotate([0, 0, 30]) cylinder(d = s / cos(30), h = nut_depth + 0.01, $fn = 6);
            translate([x, y, -1]) cylinder(d = m3_through, h = r[1] + 2);
        } else if (r[2] == "insert") {
            translate([x, y, -0.01]) cylinder(d = s, h = insert_depth + 0.01);
        } else {
            translate([x, y, -0.01]) cylinder(d = s, h = magnet_depth + 0.01);
        }
        // label in the band above the strip
        translate([x, r[0] + strip_w + band / 2, base_t - label_depth])
            linear_extrude(label_depth + 0.01)
                text(fmt(s), size = label_size, halign = "center", valign = "center");
    }
}

echo(str("Plate ", W, " x ", L, " mm. Nut AF ", nut_sizes, ", insert holes ", insert_sizes, ", magnet pockets ", magnet_sizes));

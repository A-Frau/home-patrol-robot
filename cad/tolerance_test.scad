// Tolerance test (Toleranztest) for the Bambu A1 + PETG
// Print this first and pick the size that fits, then set `clr` in the other files.
//
//   row 1: hex holes 12.0 / 12.2 / 12.4 across flats (12 mm wheel hex, adapter hex)
//   row 2: rings 25.0 / 25.3 / 25.6 inner diameter (JGA25 gearbox in the motor cradle)
//   rows 3+4: M3 holes 2.8 / 3.0 / 3.2 / 3.4 and M2.5 holes 2.3 / 2.5 / 2.7 / 2.9
//          (smaller = screw cuts its own thread, larger = screw slides through)
//
// Print flat as modelled, no supports, 0.2 mm layers, same filament and settings as the real parts.
// Nominal sizes are engraved next to each feature.

hex_sizes = [12.0, 12.2, 12.4];
ring_sizes = [25.0, 25.3, 25.6];
m3_sizes = [2.8, 3.0, 3.2, 3.4];
m25_sizes = [2.3, 2.5, 2.7, 2.9];

plate_t = 2;
hex_block_h = 6;
ring_h = 10;
ring_wall = 2.4;
hole_block_h = 5;
label_size = 3.2;
label_depth = 0.6;

pitch = 34;            // column pitch for hex and rings
$fn = 96;

plate_w = 3 * pitch;
row_hex_y = 0;
row_ring_y = 38;
row_m3_y = 70;
row_m25_y = 86;
plate_y0 = -16;
plate_y1 = 96;

function hex_circ_d(af) = af / cos(30);
function fmt(v) = str(v, v == floor(v) ? ".0" : "");   // 12 -> "12.0"

module label(txt, x, y) {
    translate([x, y, plate_t - label_depth])
        linear_extrude(label_depth + 0.01)
            text(txt, size = label_size, halign = "center", valign = "center");
}

module plate() {
    translate([0, plate_y0, 0]) cube([plate_w, plate_y1 - plate_y0, plate_t]);
}

difference() {
    union() {
        plate();
        // hex blocks
        for (i = [0 : len(hex_sizes) - 1])
            translate([pitch * (i + 0.5) - 11, row_hex_y - 11, 0]) cube([22, 22, hex_block_h]);
        // rings
        for (i = [0 : len(ring_sizes) - 1])
            translate([pitch * (i + 0.5), row_ring_y, 0])
                cylinder(d = ring_sizes[i] + 2 * ring_wall, h = ring_h);
        // small hole strips
        for (r = [row_m3_y, row_m25_y])
            translate([4, r - 4, 0]) cube([plate_w - 8, 8, hole_block_h]);
    }
    // hex holes (flats facing +-X)
    for (i = [0 : len(hex_sizes) - 1])
        translate([pitch * (i + 0.5), row_hex_y, -1])
            rotate([0, 0, 30]) cylinder(d = hex_circ_d(hex_sizes[i]), h = hex_block_h + 2, $fn = 6);
    // ring bores
    for (i = [0 : len(ring_sizes) - 1])
        translate([pitch * (i + 0.5), row_ring_y, -1]) cylinder(d = ring_sizes[i], h = ring_h + 2);
    // M3 / M2.5 holes, 4 per strip; labels on the plate below each hole
    for (row = [[row_m3_y, m3_sizes], [row_m25_y, m25_sizes]], i = [0 : 3]) {
        x = 4 + (plate_w - 8) * (i + 0.5) / 4;
        translate([x, row[0], -1]) cylinder(d = row[1][i], h = hole_block_h + 2);
    }
    // labels
    for (i = [0 : len(hex_sizes) - 1]) label(fmt(hex_sizes[i]), pitch * (i + 0.5), row_hex_y - 14);
    for (i = [0 : len(ring_sizes) - 1]) label(fmt(ring_sizes[i]), pitch * (i + 0.5), row_ring_y - 18);
    // small holes: M3 labels below the M3 strip, M2.5 labels between the two strips
    for (i = [0 : 3]) {
        x = 4 + (plate_w - 8) * (i + 0.5) / 4;
        label(fmt(m3_sizes[i]), x, row_m3_y - 8);
        label(fmt(m25_sizes[i]), x, row_m25_y - 8);
    }
}

echo(str("Plate ", plate_w, " x ", plate_y1 - plate_y0, " mm. Rows: hex AF ", hex_sizes, ", rings ", ring_sizes,
         ", M3 ", m3_sizes, ", M2.5 ", m25_sizes));

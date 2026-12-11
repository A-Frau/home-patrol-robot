// Wheel adapter (Radadapter): 4 mm flange coupling -> 12 mm hex wheel hub
// Home Patrol Robot, 4x JGA25-370 + 85 mm monster truck wheels.
//
// Stack (motor -> outside):
//   motor shaft -> flange coupling (hub toward motor, flange outward)
//   -> this adapter (flat side on the flange, 2x M3 into the flange threads)
//   -> wheel (12 mm hex socket slides over the hex boss)
//   -> M3 screw through the wheel centre into the M3 nyloc nut trapped under the adapter
//      Use M3x20 or M3x25, depending on the real wheel hub thickness (measure it: see the echo below).
//
// Why only 2 of the 4 flange holes by default:
//   The flange holes sit on a 16 mm circle (r = 8). The 12 mm hex reaches r = 6 at its
//   flats and r = 6.9 at its corners, so the M3 screw heads must pass beside the hex.
//   Screws at 0 and 180 deg sit in front of two hex flats: the head clearance only takes
//   a ~0.9 mm scallop off those flats and leaves all 6 hex corners intact (they carry the
//   torque). Screws at 90/270 would cut away 2 corners. 2x M3 is plenty for these motors.
//
// Print (Bambu A1, PETG): flat side (flange side) down on the bed, no supports.
//   0.2 mm layers, 4 walls, 40 % infill (or 100 %: it weighs ~3 g).
//   The nut pocket opens onto the bed; the hole above it uses a 2-layer bridge helper.
//   Test-print one first and adjust `clr` until the wheel slides on without play.

/* [Fit] */
// Fit clearance (total, on diameters and across flats). 0.2 = snug; try 0.3 if too tight.
clr = 0.2;
// Layer height (for the bridge helper above the nut pocket)
layer_h = 0.2;

/* [Flange coupling] */
// Flange diameter (only used for the preview ghost)
flange_d = 22;
// Bolt circle of the 4 flange holes
bolt_circle_d = 16;
// Which flange holes get a screw (deg). 0 = in front of a hex flat. See header.
screw_angles = [0, 180];

/* [Wheel hex] */
// Hex across flats (Schlüsselweite) of the wheel hub
hex_af = 12;
// Hex depth: measure the depth of the hex socket in the wheel, minus ~0.5 mm
hex_h = 4;
// Lead-in chamfer at the top of the hex
hex_chamfer = 0.6;

/* [M3 flange screws] */
m3_hole_d = 3.4;
// Socket head cap screw head diameter / height (ISO 4762: 5.5 / 3.0)
m3_head_d = 5.5;
m3_head_h = 3.0;
// Material under the screw head (clamped against the flange)
under_head = 2.0;

/* [M3 wheel retention screw] */
// M3 clearance hole through the wheel centre screw path
center_hole_d = 3.4;
// M3 nyloc nut (DIN 985): 5.5 mm across flats, ~4 mm tall. Pocket stays hexagonal so the nut cannot turn.
// Screw: M3x20 or M3x25, depending on the real wheel hub thickness.
center_nut_af = 5.5;
center_nut_h = 4.0;

/* [Disc] */
// Must cover the screw heads: >= bolt_circle_d + m3_head_d + 2*wall
disc_d = 26;

/* [Preview] */
show_coupling_ghost = false;

$fn = 64;

// ---------------------------------------------------------------- derived
head_pocket_d = m3_head_d + 0.4;
disc_t = under_head + m3_head_h + 0.2;          // heads sit 0.2 below the disc top
total_h = disc_t + hex_h;
hex_af_fit = hex_af - clr;                      // male hex, slightly undersize
nut_pocket_af = center_nut_af;                  // no clr: tolerance test 2 showed 5.5 holds the nut
nut_pocket_h = center_nut_h + 0.2;

function hex_circ_d(af) = af / cos(30);         // across corners

assert(disc_d >= bolt_circle_d + head_pocket_d + 2, "disc_d too small for the screw heads");

echo(str("Adapter height: ", total_h, " mm (disc ", disc_t, " + hex ", hex_h, ")"));
echo(str("M3 screws: length = ", under_head, " mm + flange thickness. ",
         "Check they do not touch the coupling hub/shaft (usually M3x5 or M3x6)."));
echo(str("M3 wheel screw: length = wheel hub thickness at the centre + ",
         total_h - nut_pocket_h, " mm + ~4 mm through the nyloc nut (use M3x20 or M3x25)"));

// ---------------------------------------------------------------- modules
// Hex prism with flats facing +-X (so screws at 0/180 deg sit in front of a flat)
module hex_prism(af, h) {
    rotate([0, 0, 30]) cylinder(d = hex_circ_d(af), h = h, $fn = 6);
}

module hex_boss() {
    translate([0, 0, disc_t - 0.01]) {
        hex_prism(hex_af_fit, hex_h - hex_chamfer + 0.01);
        // chamfered top: hull of full hex and a smaller hex
        hull() {
            translate([0, 0, hex_h - hex_chamfer]) hex_prism(hex_af_fit, 0.01);
            translate([0, 0, hex_h - 0.01]) hex_prism(hex_af_fit - 2 * hex_chamfer, 0.01);
        }
    }
}

module adapter() {
    difference() {
        union() {
            cylinder(d = disc_d, h = disc_t);
            hex_boss();
        }

        // M3 flange screws: clearance hole + head pocket that continues up past the hex
        for (a = screw_angles) rotate([0, 0, a]) translate([bolt_circle_d / 2, 0, 0]) {
            translate([0, 0, -0.01]) cylinder(d = m3_hole_d, h = total_h + 1);
            translate([0, 0, under_head]) cylinder(d = head_pocket_d, h = total_h);
        }

        // M3 nyloc nut trap on the flange side, hexagonal (also clears the shaft tip)
        translate([0, 0, -0.01])
            rotate([0, 0, 30]) cylinder(d = hex_circ_d(nut_pocket_af), h = nut_pocket_h + 0.01, $fn = 6);

        // Bridge helper: 1st layer a slot, 2nd layer a square, then the round hole.
        // Lets the printer bridge the pocket ceiling cleanly without supports.
        translate([0, 0, nut_pocket_h])
            translate([-center_hole_d / 2, -hex_circ_d(nut_pocket_af) / 2, -0.01])
                cube([center_hole_d, hex_circ_d(nut_pocket_af), layer_h + 0.01]);
        translate([0, 0, nut_pocket_h + layer_h - 0.01])
            translate([-center_hole_d / 2, -center_hole_d / 2, 0])
                cube([center_hole_d, center_hole_d, layer_h + 0.01]);
        translate([0, 0, nut_pocket_h + 2 * layer_h - 0.02])
            cylinder(d = center_hole_d, h = total_h);
    }
}

// ---------------------------------------------------------------- output
adapter();

if (show_coupling_ghost)
    %translate([0, 0, -4]) cylinder(d = flange_d, h = 4);

"""Unit tests for shelf_gaps.py (pure Python, no Isaac Sim needed)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "exts", "hover.extension.python",
                                "hover_extension_python_python"))
import shelf_gaps as sg  # noqa: E402

LO, HI = (0.0, 0.0, 0.0), (132.0, 534.0, 219.0)     # gondola: 132 deep (x), 534 long (y), 219 high
LEVELS = [15.0, 75.0, 135.0, 195.0]


def item(name, y0, y1, row=0, side=0, z_extra=0.0):
    """Product of width y1-y0 on a row of the gondola; side 0 = low-x face, side 1 = high-x face."""
    x0 = 10.0 if side == 0 else 90.0
    z0 = LEVELS[row] + z_extra
    return sg.Item(name, (x0, y0, z0), (x0 + 20.0, y1, z0 + 20.0))


def run(items, levels=LEVELS):
    return sg.find_shelf_gaps("/Root/SM_Shelf_T", LO, HI, items, levels)


def row_of(width, n, y_start=3.0, gap=1.0, row=0, side=0, name="SM_CFCan"):
    """n products of `width` cm, `gap` cm apart, from y_start."""
    out, y = [], y_start
    for k in range(n):
        out.append(item(f"{name}{k}", y, y + width, row, side))
        y += width + gap
    return out


class MathTest(unittest.TestCase):
    def test_worked_example(self):
        # 3 products of 30 cm with a 66 cm hole: capacity floor((66 + 1) / (30 + 1)) = 2
        its = [item("SM_PFCatFood1", 3, 33), item("SM_PFCatFood2", 34, 64), item("SM_PFCatFood3", 65, 95),
               item("SM_PFCatFood4", 161, 191), item("SM_PFCatFood5", 192, 222)]
        # fill the rest of the row so the end gap is below the 2-item threshold
        its += [item(f"SM_PFCatFood{k}", 223 + 31 * k, 253 + 31 * k) for k in range(10)]
        res = run(its)
        gaps = [g for g in res.gaps if g.side == 0 and g.row == 1]
        self.assertEqual(len(gaps), 1)
        g = gaps[0]
        self.assertAlmostEqual(g.length_cm, 66.0, 1)
        self.assertEqual(g.items, 2)
        self.assertEqual(g.kind, "gap")
        self.assertEqual(g.basis, "row")
        self.assertEqual(g.product, "PF Cat Food")
        self.assertAlmostEqual(g.lo[1], 95.0)
        self.assertAlmostEqual(g.hi[1], 161.0)

    def hole(self, length):
        """Gaps (row 1, face 0) of a row of 30 cm products with one hole of `length` cm after the third product."""
        start = 95.0 + length          # row_of(30, 3) ends at y = 95
        its = row_of(30, 3) + [item("SM_CFCan9", start, start + 30)]
        its += [item(f"SM_CFCan1{k}", start + 31 * (k + 1), start + 31 * (k + 1) + 30) for k in range(8)]
        return [g for g in run(its).gaps if g.side == 0 and g.row == 1 and g.kind == "gap"
                and abs(g.length_cm - length) < 0.5]

    def test_packing_uses_n_minus_one_spacings(self):
        # 2 items of 30 cm + 1 cm between them need 61 cm: a 61 cm hole holds 2, a 60 cm hole holds only 1
        self.assertEqual([g.items for g in self.hole(61)], [2])
        self.assertEqual([g.items for g in self.hole(60)], [1])

    def test_one_item_is_enough(self):
        # MIN_CAPACITY is 1: a hole that fits a single product is empty space (30 cm item needs 30 cm)
        self.assertEqual(sg.MIN_CAPACITY, 1)
        self.assertEqual([g.items for g in self.hole(40)], [1])
        self.assertEqual([g.items for g in self.hole(30)], [1])

    def test_gap_too_small_for_one_item_is_ignored(self):
        # normal spacing between neighbours (16 cm, 29 cm hole for a 30 cm product) is not empty space
        self.assertEqual(self.hole(16), [])
        self.assertEqual(self.hole(29), [])

    def test_overlap_is_merged(self):
        # two items stacked in depth over the same stretch must not create a gap between them
        its = [item("SM_A1", 3, 40), item("SM_A2", 10, 35), item("SM_A3", 40, 70)]
        res = run(its)
        row1 = [g for g in res.gaps if g.side == 0 and g.row == 1]
        self.assertTrue(all(g.lo[1] >= 70 for g in row1))

    def test_empty_row_is_one_box(self):
        # row 2 has nothing at all, rows 1 / 3 / 4 hold products
        its = row_of(30, 17, row=0) + row_of(30, 17, row=2) + row_of(30, 17, row=3)
        res = run(its)
        empty = [g for g in res.gaps if g.side == 0 and g.kind == "row_empty"]
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0].row, 2)
        self.assertEqual(empty[0].items, int((534 - 6) // 31))
        self.assertAlmostEqual(empty[0].lo[1], 3.0)
        self.assertAlmostEqual(empty[0].hi[1], 531.0)

    def test_sides_are_separate(self):
        its = row_of(30, 17, side=0) + row_of(30, 5, side=1)
        res = run(its)
        self.assertFalse([g for g in res.gaps if g.side == 0 and g.row == 1])
        self.assertTrue([g for g in res.gaps if g.side == 1 and g.row == 1])
        side1 = [g for g in res.gaps if g.side == 1 and g.row == 1][0]
        self.assertGreaterEqual(side1.lo[0], 66.0)          # box lies on the high-x half of the depth

    def test_box_geometry(self):
        res = run(row_of(30, 3))
        g = [g for g in res.gaps if g.side == 0 and g.row == 1][0]
        self.assertAlmostEqual(g.lo[2], 15.0)
        self.assertAlmostEqual(g.hi[2], 75.0 - sg.BOARD_CM)
        top = [g for g in res.gaps if g.side == 0 and g.row == 4]
        self.assertTrue(top == [] or abs(top[0].hi[2] - (219.0 - sg.TOP_CLEAR_CM)) < 1e-6)

    def test_few_items_use_shelf_width(self):
        # row 1 has a single product; the width comes from the dense row 2
        its = row_of(30, 17, row=1) + [item("SM_CFCan99", 3, 33, row=0)]
        res = run(its)
        g = [g for g in res.gaps if g.side == 0 and g.row == 1][0]
        self.assertEqual(g.basis, "shelf")
        self.assertEqual(g.items, int((531 - 33) // 31))

    def test_signs_and_tall_things_are_not_products(self):
        its = row_of(30, 17) + [sg.Item("SM_Ad_Sale1", (10, 100, 15), (12, 427, 60)),
                                sg.Item("SM_AisleNumber2", (10, 200, 15), (12, 230, 30))]
        res = run(its)
        self.assertFalse([g for g in res.gaps if g.side == 0 and g.row == 1])

    def test_items_on_top_of_the_shelf_are_ignored(self):
        # a product resting on top of the shelf (z 220 >= shelf top - 20) does not count as stock of row 4
        its = row_of(30, 17) + [item("SM_Top1", 200, 230, row=3, z_extra=25.0)]
        res = run(its)
        top = [g for g in res.gaps if g.row == 4 and g.side == 0]
        self.assertEqual([g.kind for g in top], ["row_empty"])

    def test_no_levels_no_gaps(self):
        self.assertEqual(run(row_of(30, 3), levels=[]).gaps, [])

    def test_wide_long_axis_x(self):
        # a shelf that is longer in x than in y: long axis = x
        res = sg.find_shelf_gaps("/s", (0, 0, 0), (208, 63, 150), [
            sg.Item("SM_Bread1", (3, 10, 15), (33, 30, 35)), sg.Item("SM_Bread2", (34, 10, 15), (64, 30, 35)),
            sg.Item("SM_Bread3", (65, 10, 15), (95, 30, 35)), sg.Item("SM_Bread4", (170, 10, 15), (200, 30, 35))],
            [15.0, 75.0])
        self.assertEqual(res.axis, 0)
        g = [g for g in res.gaps if g.row == 1 and g.kind == "gap"]
        self.assertTrue(g)
        self.assertAlmostEqual(g[0].lo[0], 95.0)


class OtherFixturesTest(unittest.TestCase):
    def test_one_sided_bread_shelf(self):
        # 208 long, 63 deep: one face over the whole depth; a 194 cm pile fills row 1, row 2 is empty, 2 baguettes on row 3
        lv = [25.0, 76.0, 130.0, 181.0]
        its = [sg.Item("SM_Baguette_Stacked", (5.0, 7.0, 24.0), (59.0, 201.0, 43.0)),
               sg.Item("SM_Baguette5", (20.0, 10.0, 130.0), (38.0, 77.0, 137.0)),
               sg.Item("SM_Baguette6", (20.0, 80.0, 130.0), (38.0, 146.0, 137.0))]
        # long axis here is x (208) - build the shelf box accordingly
        its = [sg.Item(i.name, (i.lo[1], i.lo[0], i.lo[2]), (i.hi[1], i.hi[0], i.hi[2])) for i in its]
        res = sg.find_shelf_gaps("/w", (0.0, 0.0, 0.0), (208.0, 63.0, 194.0), its, lv, single=True, free_top=True, max_item_cm=230.0)
        self.assertTrue(res.single)
        self.assertEqual({g.side for g in res.gaps}, {0})
        rows = {g.row: g for g in res.gaps}
        self.assertNotIn(1, rows)                                  # the pile fills row 1 (8 cm left: no item fits)
        self.assertEqual(rows[2].kind, "row_empty")
        self.assertEqual(rows[4].kind, "row_empty")
        self.assertEqual((rows[2].lo[1], rows[2].hi[1]), (0.0, 63.0))   # whole depth
        self.assertAlmostEqual(rows[4].hi[2], 194.0 - sg.TOP_CLEAR_CM)  # top tier box stays inside the shelf

    def test_face_without_products_borrows_the_fixture_width(self):
        # all products stand on face 0; face 1 is empty: its rows become "row empty" boxes sized with face 0's item width
        res = run(row_of(30, 17, row=0) + row_of(30, 17, row=1))
        face1 = [g for g in res.gaps if g.side == 1]
        self.assertEqual(sorted(g.row for g in face1 if g.kind == "row_empty"), [1, 2, 3, 4])
        self.assertTrue(all(g.basis == "shelf" and g.item_cm == 30.0 for g in face1))

    def test_wide_pile_is_a_product_only_where_allowed(self):
        self.assertFalse(sg.is_product("SM_Baguette_Stacked", (0, 0, 0), (194, 54, 19)))
        self.assertTrue(sg.is_product("SM_Baguette_Stacked", (0, 0, 0), (194, 54, 19), max_cm=230.0))

    def test_free_top_keeps_items_that_start_at_the_top(self):
        # a stand 96 high with a tier at 96: without free_top the crates on it are ignored as "resting on top"
        crates = [sg.Item(f"SM_FruitCrate{k}", (10.0, 10.0 + 80 * k, 96.0), (60.0, 60.0 + 80 * k, 114.0)) for k in range(3)]
        lv = [47.0, 96.0]
        a = sg.find_shelf_gaps("/p", (0.0, 0.0, 0.0), (100.0, 600.0, 96.0), crates, lv)
        b = sg.find_shelf_gaps("/p", (0.0, 0.0, 0.0), (100.0, 600.0, 96.0), crates, lv, free_top=True)
        self.assertEqual(a.gaps, [])                                  # every crate was ignored: nothing to measure a gap against
        self.assertTrue([g for g in b.gaps if g.row == 2 and g.kind == "gap"])
        self.assertGreater(max(g.hi[2] for g in b.gaps if g.row == 2), 96.0)    # box of the top tier stands above the stand top


class HelperTest(unittest.TestCase):
    def test_product_type(self):
        self.assertEqual(sg.product_type("SM_PFCatFood32_HalfFull"), "PF Cat Food")
        self.assertEqual(sg.product_type("SM_CFCan37"), "CF Can")
        self.assertEqual(sg.product_type("SM_Packet1_1_Chips_Stacked"), "Packet Chips")

    def test_row_levels(self):
        zs = [15] * 30 + [17] * 10 + [75] * 25 + [135] * 40 + [193] * 12 + [195] * 12 + [220] * 3 + [95] * 2
        lv = sg.row_levels(zs)
        self.assertEqual(len(lv), 4)
        self.assertAlmostEqual(lv[0], (15 * 30 + 17 * 10) / 40, 3)
        self.assertAlmostEqual(lv[3], 194.0, 3)

    def test_face_side(self):
        self.assertEqual(sg.face_side(-50, 60), 0)
        self.assertEqual(sg.face_side(200, 60), 1)

    def test_summary(self):
        res = run(row_of(30, 3))
        s = sg.shelf_summary(res, detail=True)
        self.assertEqual(s["count"], len(res.gaps))
        self.assertEqual(s["missing"], sum(g.items for g in res.gaps))
        self.assertEqual(len(s["gaps"]), s["count"])
        self.assertEqual(set(s["gaps"][0]), {"id", "side", "row", "kind", "length_cm", "items", "product", "basis"})


if __name__ == "__main__":
    unittest.main()

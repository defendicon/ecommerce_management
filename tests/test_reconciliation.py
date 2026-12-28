from datetime import date
from unittest import TestCase
from io import BytesIO
from openpyxl import Workbook

from ecommerce_management.reconciliation import candidates, validate_link, scope
from ecommerce_management.review import bookings, HEADERS


class Reconciliation(TestCase):
    def setUp(self):
        self.sale = dict(name="I1", customer="Web", company="Co", docstatus=1, grand_total=100,
                         currency="PKR", is_return=0, posting_date="2026-02-03", outstanding_amount=0,
                         custom_cn_number="00001")
        self.cn = "PX-00001"
        self.row = dict(date="2026-02-03", cod=100, status="Delivered", fee=20)

    def match(self, **changes):
        return candidates([self.sale], {self.cn:self.row | changes}, [])[0]

    def test_strict(self):
        result = self.match()
        self.assertTrue(result["matched"])
        self.assertIn("Verify short CN", result["issue"])
        self.assertIn("Historical", result["issue"])
        self.assertFalse(result["pending"])

    def test_full_reference_vs_suggestion(self):
        self.assertFalse(self.match()["linked"])
        self.sale["custom_ec_cn"] = self.cn
        self.assertTrue(self.match()["linked"])
        other = self.match(cod=99)
        self.assertTrue(other["linked"])
        self.assertFalse(other["matched"])
        self.assertEqual(other["review_category"], "Linked variance")
        self.assertTrue(other["needs_review"])
        self.assertFalse(other["variance_link"])

    def test_variance_only_after_individual_check(self):
        for amount in (99, 101):
            r = self.match(cod=amount, date="2026-02-05")
            self.assertTrue(r["variance_link"])
            self.assertFalse(r["can_link"] or r["matched"] or r["bulk_ready"])
        for changes in [dict(cod=98), dict(cod=99, status="Returned"), dict(cod=99, date="2026-02-07")]:
            self.assertFalse(self.match(**changes)["variance_link"])
        self.sale["custom_cn_number"] = ""
        self.assertFalse(self.match(cod=99)["variance_link"])

    def test_primary_reason(self):
        self.assertEqual(self.match(date="2026-02-05")["review_category"], "Date difference")
        self.assertEqual(self.match(date="2026-02-05",cod=99)["review_category"], "Amount difference")
        self.sale["custom_cn_number"] = ""
        self.assertEqual(self.match(status="UnDelivered")["review_category"], "Undelivered")
        self.assertEqual(self.match()["review_category"], "Missing invoice reference")
        self.assertFalse(self.match(status="Return Submitted")["review_category"])

    def test_return_receipt_is_separate(self):
        row = self.row | dict(status="Return Submitted")
        ship = dict(invoice="I1", courier="PostEx", tracking=self.cn, return_received=1)
        parcel = candidates([self.sale], {self.cn:row}, [ship])[0]
        self.assertTrue(parcel["received_return"])
        self.assertFalse(parcel["linked"])
        self.assertFalse(self.match(status="Return Submitted")["received_return"])

    def test_delays(self):
        for day in (4, 5, 6):
            result = self.match(date=f"2026-02-0{day}")
            self.assertIn("Suggested", result["issue"])
            self.assertFalse(result["matched"])
            self.assertTrue(result["can_link"])
        for day in (2, 7):
            self.assertFalse(self.match(date=f"2026-02-0{day}")["can_link"])

    def test_linked_delay(self):
        self.sale["custom_ec_cn"] = self.cn
        for d in ("04", "05", "06"):
            result = self.match(date="2026-02-" + d)
            self.assertTrue(result["linked"])
            self.assertNotIn("Suggested", result["issue"])
            self.assertFalse(result["needs_review"] or result["matched"] or result["bulk_ready"])
        self.sale["outstanding_amount"] = 100
        self.assertTrue(self.match(date="2026-02-05")["pending"])
        self.assertFalse(self.match(date="2026-02-05")["needs_review"])

    def test_delay_does_not_hide_exceptions(self):
        self.sale["custom_ec_cn"] = self.cn
        for change in [dict(date="2026-02-07"), dict(date="2026-02-02"),
                       dict(date="2026-02-05", cod=99), dict(date="2026-02-05", status="UnDelivered")]:
            self.assertTrue(self.match(**change)["needs_review"])
        self.sale["outstanding_amount"] = 80
        self.assertEqual(self.match(date="2026-02-05")["review_category"], "Partial or adjusted balance")

    def test_difference(self):
        self.sale["outstanding_amount"] = 80
        m = self.match(cod=99)
        self.assertTrue(m["pending"])
        self.assertIn("+1.00", m["issue"])
        self.assertFalse(m["can_link"])
        self.assertFalse(m["matched"])

    def test_duplicate(self):
        for sales,rows in [([self.sale, self.sale|dict(name="I2")], {self.cn:self.row}),
                           ([self.sale],{self.cn:self.row, "AA-00001":self.row})]:
            for r in candidates(sales, rows, []):
                self.assertFalse(r["matched"] or r["can_link"])
                self.assertIn("ambiguous", r["issue"])

    def test_suggestion(self):
        self.sale["custom_cn_number"] = ""
        m = self.match()
        self.assertEqual(m["invoices"], ["I1"])
        self.assertTrue(m["missing"])
        self.assertFalse(m["matched"] or m["pending"])

    def test_return(self):
        for status in ["Return Submitted","MOVED to ORIGIN BRANCH"]:
            m = self.match(status=status)
            self.assertTrue(m["returned"])
            self.assertFalse(m["can_link"] or m["pending"])

    def test_link_rules(self):
        validate_link(self.sale, self.cn, self.row, "Co", "Web")
        for key, val in dict(docstatus=2, customer="X", company="X", custom_ec_cn="A",
                grand_total=101, custom_cn_number="22222", currency="EUR", is_return=1,
                posting_date="2026-01-10").items():
            with self.subTest(field=key), self.assertRaises(ValueError):
                validate_link(self.sale | {key:val}, self.cn, self.row, "Co", "Web")

    def test_scope(self):
        start, end = date(2026,2,1), date(2026,2,28)
        self.assertFalse(scope(self.sale, "Co", start, end))
        for key, val in dict(company="X", currency="USD", is_return=1, posting_date="2026-01-31").items():
            self.assertTrue(scope(self.sale | {key:val}, "Co", start, end))

    def test_private_contacts_opt_in(self):
        wb = Workbook()
        wb.active.append(HEADERS)
        wb.active.append(["2026-02-03",self.cn," Sample ","001234","Co","City",100,"Delivered","",20])
        buf = BytesIO()
        wb.save(buf)
        self.assertNotIn("phone", bookings(buf)[self.cn])
        record = bookings(buf, contacts=True)[self.cn]
        self.assertEqual((record["buyer"], record["phone"]), ("Sample","001234"))


class ReviewActions(TestCase):
    def setUp(self):
        from importlib.util import module_from_spec, spec_from_file_location
        from pathlib import Path
        import sys
        from unittest.mock import MagicMock, patch

        db = self.db = MagicMock()
        db.whitelist.side_effect = lambda **kwargs: lambda fn: fn
        db.throw.side_effect = ValueError
        spec = spec_from_file_location("ecommerce_management.review_test",
            Path(__file__).parents[1] / "ecommerce_management/review_actions.py")
        self.api = module_from_spec(spec)
        with patch.dict(sys.modules, {"frappe":db}):
            spec.loader.exec_module(self.api)
        review, sale = MagicMock(), MagicMock()
        self.sale = sale
        sale.name = "INV1"
        sale.as_dict.return_value = dict(name="INV1", company="Co", customer="Web", currency="PKR",
            posting_date="2026-01-01", grand_total=100, is_return=0, docstatus=1)
        review.modified = "stamp"
        review._rows.return_value = {"PX00001": dict(shipper="Co", date="2026-01-02",
            status="Delivered", cod=100)}
        db.get_single.return_value.company = "Co"
        db.get_single.return_value.customer = "Web"
        db.get_doc.side_effect = lambda kind,*a,**k: {"Company":None, "Sales Invoice":sale,
                                                     "EC Booking Review":review}[kind]
        db.db.exists.return_value = False
        db.get_all.return_value = []
        self.args = dict(review="R", invoice="INV1", cn="PX00001", modified="stamp",
                         booking_date="2026-01-02", cod="100")

    def test_manual_link(self):
        self.api.link_invoice(**self.args)
        self.sale.check_permission.assert_any_call("write")
        self.assertEqual(self.sale.custom_ec_cn, "PX00001")
        self.sale.save.assert_called_once()
        self.sale.add_comment.assert_called_once()
        self.db.new_doc.assert_not_called()
        self.db.db.commit.assert_not_called()

    def test_blocked(self):
        with self.assertRaises(ValueError):
            self.api.link_invoice(**(self.args | dict(modified="changed")))
        self.db.get_all.return_value = ["conflict"]
        with self.assertRaises(ValueError):
            self.api.link_invoice(**self.args)
        self.db.only_for.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            self.api.link_invoice(**self.args)
        self.sale.save.assert_not_called()

    def batch(self):
        import json
        from unittest.mock import MagicMock
        self.db.parse_json.side_effect = json.loads
        review = self.db.get_doc("EC Booking Review")
        previous = self.db.get_doc.side_effect
        other = MagicMock()
        other.name = "INV2"
        self.db.get_doc.side_effect = lambda kind, name, **kw: (other if name == "INV2"
                                                               else previous(kind, name, **kw))
        first = self.sale.as_dict.return_value
        first.update(posting_date="2026-01-02", custom_cn_number="00001", outstanding_amount=0)
        other.as_dict.return_value = dict(first, name="INV2", custom_cn_number="00002")
        review._rows.return_value["PX00002"] = dict(review._rows.return_value["PX00001"])
        items = [dict(cn="PX0000"+n, invoice="INV"+n, booking_date="2026-01-02", cod="100")
                 for n in ("1","2")]
        return other, lambda: self.api.bulk_link("R","stamp",json.dumps(items)), items

    def test_bulk_success(self):
        other, run, _ = self.batch()
        self.assertEqual(run(), ["INV1", "INV2"])
        self.assertEqual(other.custom_ec_cn, "PX00002")
        self.assertEqual(self.sale.custom_ec_cn, "PX00001")
        self.db.db.commit.assert_not_called()
        self.db.new_doc.assert_not_called()

    def test_bulk_all_or_none(self):
        other, run, items = self.batch()
        row = other.as_dict.return_value
        for key, value in dict(custom_ec_cn="FULL", custom_cn_number="", posting_date="2026-01-01",
                               grand_total=99, outstanding_amount=50).items():
            old = row.get(key)
            row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                run()
            row[key] = old
        items[1] = items[0]
        with self.assertRaises(ValueError):
            run()
        self.sale.save.assert_not_called()
        other.save.assert_not_called()

    def test_difference_endpoint(self):
        sale = self.sale.as_dict.return_value
        sale.update(custom_cn_number="00001", grand_total=101, outstanding_amount=0)
        self.sale.grand_total = 101
        args = dict(self.args, total="101", evidence="Slip 8")
        with self.assertRaises(ValueError):
            self.api.link_invoice(**self.args)
        for bad in [dict(evidence=" "),dict(total="99")]:
            with self.assertRaises(ValueError):
                self.api.link_difference(**(args|bad))
        sale["outstanding_amount"] = 1
        with self.assertRaises(ValueError):
            self.api.link_difference(**args)
        self.sale.save.assert_not_called()
        sale["outstanding_amount"] = 0
        self.db.utils.escape_html.side_effect = str
        self.assertEqual(self.api.link_difference(**args),"INV1")
        self.assertIn("Slip 8",self.sale.add_comment.call_args.args[1])
        self.assertEqual(self.sale.custom_ec_cn,"PX00001")
        self.assertEqual(self.sale.grand_total,101)
        self.db.new_doc.assert_not_called()

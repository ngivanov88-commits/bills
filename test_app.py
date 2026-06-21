import unittest

from app import build_qr_payload, calculate_total, parse_xml_classes


class FeeScenarioTests(unittest.TestCase):
    def test_current_xml_full_registration(self):
        rows = parse_xml_classes()
        self.assertEqual(rows[0]["classNo"], "3")
        self.assertEqual(rows[0]["itemsCount"], 12)
        self.assertEqual(calculate_total(rows, use21=True, use24=True), {"fee21": 4000, "fee24": 14000, "total": 18000})

    def test_one_class_ten_items_full_registration(self):
        rows = [{"classNo": "3", "itemsCount": 10}]
        self.assertEqual(calculate_total(rows, use21=True, use24=True), {"fee21": 4000, "fee24": 13000, "total": 17000})

    def test_two_classes_without_extra_items(self):
        rows = [{"classNo": "3", "itemsCount": 10}, {"classNo": "5", "itemsCount": 10}]
        self.assertEqual(calculate_total(rows, use21=True, use24=True), {"fee21": 5000, "fee24": 15500, "total": 20500})

    def test_two_classes_with_extra_items(self):
        rows = [{"classNo": "3", "itemsCount": 12}, {"classNo": "5", "itemsCount": 11}]
        self.assertEqual(calculate_total(rows, use21=True, use24=True), {"fee21": 5000, "fee24": 17000, "total": 22000})

    def test_filing_only_three_classes(self):
        rows = [{"classNo": "3", "itemsCount": 1}, {"classNo": "5", "itemsCount": 1}, {"classNo": "35", "itemsCount": 1}]
        self.assertEqual(calculate_total(rows, use21=True, use24=False), {"fee21": 6000, "fee24": 0, "total": 6000})

    def test_examination_only_one_class(self):
        rows = [{"classNo": "3", "itemsCount": 9}]
        self.assertEqual(calculate_total(rows, use21=False, use24=True), {"fee21": 0, "fee24": 13000, "total": 13000})

    def test_qr_payload_contains_budget_requisites_and_kopecks(self):
        payload = build_qr_payload(
            {
                "amountRub": 18000,
                "payerName": "Тестовый заявитель",
                "payerAddress": "Москва",
                "payerInn": "7700000000",
                "purpose": "Пошлина по п. 2.1, 2.4",
            }
        )
        self.assertIn("ST00012|", payload)
        self.assertIn("CBC=16811505020016000140", payload)
        self.assertIn("OKTMO=45318000", payload)
        self.assertIn("Sum=1800000", payload)
        self.assertIn("Purpose=Пошлина по п. 2.1, 2.4", payload)


if __name__ == "__main__":
    unittest.main()

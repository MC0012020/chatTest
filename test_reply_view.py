import unittest

from reply_view import blocks


class ReplyTests(unittest.TestCase):
    def test_weather(self):
        text = "**薛城**\n| 日期 | 天气 |\n|:--|--:|\n|今天|多云|\n## 滕州"
        self.assertEqual(list(blocks(text)), [
            ("title", "薛城"), ("table", [["日期", "天气"], ["今天", "多云"]]),
            ("title", "滕州")])

    def test_traffic_and_ranking(self):
        text = "分类 | 下载\n---|---\n**总计** | **1.22 GB**\n\n1. **python.exe**"
        self.assertEqual(list(blocks(text)), [
            ("table", [["分类", "下载"], ["**总计**", "**1.22 GB**"]]),
            ("body", "1. **python.exe**")])

    def test_literal_code_and_incomplete_table(self):
        text = "```sh\na|b\n---|---\n```\n|日期|天气|\n|---|"
        self.assertEqual(list(blocks(text)), [
            ("code", "a|b\n---|---"), ("body", "|日期|天气|"), ("body", "|---|")])

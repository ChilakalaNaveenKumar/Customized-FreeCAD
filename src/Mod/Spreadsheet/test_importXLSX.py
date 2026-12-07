# SPDX-License-Identifier: LGPL-2.1-or-later

import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch, MagicMock

import FreeCAD

import importXLSX
from importXLSX import FormulaTranslator, getText, handleStrings


class TestFormulaTranslator(unittest.TestCase):
    def test_translate_expressions(self):
        # With
        formulas_and_expressions = [
            ("1=2", "1==2"),
            ("a<b", "a<b"),
            ("a>b", "a>b"),
            ("1<>2", "1!=2"),
            ("a>=b", "a>=b"),
            ("a<=b", "a<=b"),
            ("a!b", "a.b"),
            ("a+b", "a+b"),
            ("a-b", "a-b"),
            ("a*b", "a*b"),
            ("a/b", "a/b"),
            ("a^b", "a^b"),
            ("c*(a+b)", "c*(a+b)"),
            ("IF(a=b, c, d)", "(a==b? c: d)"),
            ("ABS(a)", "abs(a)"),
            ("ACOS(a)", "pi/180deg*acos(a)"),
            ("ASIN(a)", "pi/180deg*asin(a)"),
            ("ATAN(a)", "pi/180deg*atan(a)"),
            ("ATAN2(a)", "pi/180deg*atan2(a)"),
            ("COS(a)", "cos(1rad*(a))"),
            ("COSH(a)", "cosh(1rad*(a))"),
            ("EXP(a)", "exp(a)"),
            ("LOG(n)", "log(n)"),
            ("LOG10(n)", "log10(n)"),
            ("MOD(n,d)", "mod(n,d)"),
            ("POWER(n,p)", "pow(n,p)"),
            ("SIN(a)", "sin(1rad*(a))"),
            ("SINH(a)", "sinh(1rad*(a))"),
            ("SQRT(a)", "sqrt(a)"),
            ("TAN(a)", "tan(1rad*(a))"),
            ("TANH(a)", "tanh(1rad*(a))"),
            ("AVERAGE(a,b,c)", "average(a,b,c)"),
            ("COUNT(a,b,c)", "count(a,b,c)"),
            ("MAX(a,b,c)", "max(a,b,c)"),
            ("MIN(a,b,c)", "min(a,b,c)"),
            ("STDEVA(a,b,c)", "stddev(a,b,c)"),
            ("SUM(a,b,c)", "sum(a,b,c)"),
            ("PI", "pi"),
            ("_xlfn.CEILING.MATH(a)", "ceil(a)"),
            ("_xlfn.FLOOR.MATH(a)", "floor(a)"),
        ]

        # When
        result = []
        for formula, _ in formulas_and_expressions:
            translator = FormulaTranslator()
            result.append(translator.translateForm(formula))

        # Then
        expected = [f"={expression}" for _, expression in formulas_and_expressions]
        self.assertListEqual(expected, result)

    def test_translate_multi_character_branching_operators(self):
        # With
        formulas_and_expressions = [
            ("1<>2", "1!=2"),
            ("a>=b", "a>=b"),
            ("a<=b", "a<=b"),
        ]

        # When
        result = []
        for formula, _ in formulas_and_expressions:
            translator = FormulaTranslator()
            result.append(translator.translateForm(formula))

        # Then
        expected = [f"={expression}" for _, expression in formulas_and_expressions]
        self.assertListEqual(expected, result)

    def test_translate_nested_expression(self):
        # With
        formulas_and_expressions = [
            (
                "IF(a<b+c,0.1+SIN(0.5),0.3+MAX(COS(0.2),SIN(0.1)))",
                "(a<b+c?0.1+sin(1rad*(0.5)):0.3+max(cos(1rad*(0.2)),sin(1rad*(0.1))))",
            ),
        ]

        # When
        result = []
        for formula, _ in formulas_and_expressions:
            translator = FormulaTranslator()
            result.append(translator.translateForm(formula))

        # Then
        expected = [f"={expression}" for _, expression in formulas_and_expressions]
        self.assertListEqual(expected, result)


_WORKBOOK = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="Sheet 1" sheetId="1" r:id="rId1"/></sheets>
<definedNames>
<definedName name="Price">'Sheet 1'!$B$1</definedName>
<definedName name="Block">'Sheet 1'!$B$1:$B$3</definedName>
</definedNames>
</workbook>"""

_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="worksheet" Target="/xl/worksheets/sheet1.xml"/>
</Relationships>"""

_STRINGS = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<si><r><t>Hel</t></r><r><t>lo</t></r></si>
<si><t>Tail</t><rPh sb="0" eb="1"><t>phonetic</t></rPh></si>
<si><t>After</t></si>
</sst>"""

_SHEET = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>5</v></c>
<c r="E1"><f t="shared" ref="E1:E3" si="0">B1*2</f><v>10</v></c><c r="F1" t="b"><v>1</v></c></row>
<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2"><v>7</v></c>
<c r="E2"><f t="shared" si="0"/><v>14</v></c></row>
<row r="3"><c r="A3" t="s"><v>2</v></c><c r="B3"><v>9</v></c>
<c r="E3"><f t="shared" si="0"/><v>18</v></c></row>
</sheetData></worksheet>"""


class TestImportWorkbook(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.gettempdir(), "importXLSX_test.xlsx")
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("xl/workbook.xml", _WORKBOOK)
            z.writestr("xl/_rels/workbook.xml.rels", _RELS)
            z.writestr("xl/sharedStrings.xml", _STRINGS)
            z.writestr("xl/worksheets/sheet1.xml", _SHEET)
        self.doc = importXLSX.open(self.path)

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)
        os.remove(self.path)

    def test_get_text_joins_all_text_nodes(self):
        import xml.dom.minidom

        dom = xml.dom.minidom.parseString("<a>one<b/>two</a>")
        self.assertEqual(getText(dom.documentElement.childNodes), "onetwo")
        self.assertEqual(getText([]), "")

    def test_rich_text_and_phonetic_strings_keep_indexes(self):
        sheet = self.doc.Objects[0]
        self.assertEqual(sheet.get("A1"), "Hello")
        self.assertEqual(sheet.get("A2"), "Tail")
        self.assertEqual(sheet.get("A3"), "After")

    def test_shared_formulas_are_expanded(self):
        sheet = self.doc.Objects[0]
        self.assertEqual(sheet.getContents("E2"), "=B2 * 2")
        self.assertEqual(sheet.get("E3"), 18)

    def test_defined_names_with_quoted_sheet_and_ranges(self):
        sheet = self.doc.Objects[0]
        self.assertEqual(sheet.getCellFromAlias("Price"), "B1")
        self.assertIsNone(sheet.getCellFromAlias("Block"))

    def test_boolean_cells_are_imported(self):
        self.assertEqual(self.doc.Objects[0].get("F1"), 1)

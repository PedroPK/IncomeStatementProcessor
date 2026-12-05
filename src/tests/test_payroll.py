"""Contracheques sintéticos, sem dados pessoais ou documentos reais."""
from dataclasses import replace
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import MagicMock
import zipfile

import pytest
from openpyxl import load_workbook

from src.extractor import extract_zip
from src.dashboard_generator import generate_dashboard_html
from src.main import _parse_file_map, load_config, validate_single_taxpayer
from src.models import Entry
from src.parser import parse_accenture, parse_file
from src.sheets_writer import _build_para_irpf_df, _build_totais_df
from src.xlsx_writer import _entries_to_df, write_xlsx


def _pdf(path: Path, *, centered: bool = False, total: str = '1.500,00',
         reference: str = '03/2026', title: str = 'RECIBO DE PAGAMENTO',
         blank: bool = False, bonus_description: str = 'Bonus',
         company: str = 'EMPRESA EXEMPLO LTDA', cnpj: str = '00.000.000/0001-00',
         separate_cnpj: bool = False, same_line_name: bool = False,
         same_line_reference: bool = False, salary_code: str = '1000',
         employee_id: str = '12345', cpf: str = '', discount_x: int = 480,
         adjacent_name_header: bool = False, right_align_deductions: bool = False,
         company_header: str = 'Empresa', note: str = '',
         full_name_header: bool = False,
         payroll_rows: list[tuple[str, str, str, str, str]] | None = None,
         expense_total: str = '210,00',
         three_column_totals: bool = False) -> Path:
    """Cria um PDF mínimo com texto e colunas posicionados, sem dependências extras."""
    commands: list[str] = []

    def text(x: float, y: int, value: str) -> None:
        encoded = ''.join(f'\\{b:03o}' for b in value.encode('cp1252'))
        commands.append(f'BT /F1 8 Tf {x} {y} Td ({encoded}) Tj ET')

    def deduction_position(value: str) -> float:
        if not right_align_deductions:
            return discount_x
        width = sum(4.448 if char.isdigit() else 2.224 for char in value)
        return discount_x - width

    if not blank:
        text(40, 780, title)
        text(40, 760, company_header)
        text(400, 760, 'CNPJ')
        text(40, 745, company)
        if separate_cnpj:
            text(400, 735, f'CNPJ: {cnpj}')
        else:
            text(400, 745, cnpj)
        if centered:
            text(40, 725, 'ID Global')
            text(150, 725, 'Nome')
            text(40, 710, employee_id)
            text(150, 710, 'PESSOA DE TESTE')
        else:
            text(40, 725, 'Nome da empresa:')
            text(400, 725, 'CNPJ:')
            text(40, 710, company)
            text(400, 710, cnpj)
            text(40, 690, 'Nome' if adjacent_name_header or full_name_header else 'Nome:')
            if full_name_header:
                text(80, 690, 'Completo:')
            text(300, 690, 'Cargo' if adjacent_name_header else 'Matrícula:')
            if same_line_name:
                text(100, 690, 'PESSOA DE TESTE')
                text(40, 675, 'FUNCIONARIO')
            else:
                text(40, 675, 'PESSOA DE TESTE')
            text(300, 675, 'ANALISTA' if adjacent_name_header else employee_id)
        if cpf:
            text(400, 675, f'CPF: {cpf}')
        text(360 if same_line_reference else 444, 650,
             'Ref.' if centered else 'Referência:')
        text(505, 650, 'Dt.Pagto.')
        if same_line_reference:
            text(430, 650, reference)
        else:
            text(439 if centered else 444, 635, reference)
        text(500, 635, '31/03/2026')
        text(40, 610, 'Código')
        text(190 if centered else 80, 610, 'Descrição')
        text(280, 610, 'Qtde')
        text(350, 610, 'Proventos' if centered else 'Provento')
        text(460, 610, 'Descontos' if centered else 'Desconto')
        rows = payroll_rows or [
            (salary_code, 'Salário', '30,00', '1.000,00', ''),
            ('3026', bonus_description, '', '300,00', ''),
            ('3300', 'Anuênio', '7,00', '200,00', ''),
            ('/314', 'INSS', '14,00', '', '100,00'),
            ('/401', 'IRRF', '27,50', '', '50,00'),
            ('71B0', 'Plano dental', '', '', '20,00'),
            ('7600', 'Prev. PGBL', '', '', '30,00'),
            ('X999', 'Evento especial', '', '', '10,00'),
        ]
        for i, row in enumerate(rows):
            for x, value in zip((40, 80, 290, 365, deduction_position(row[4])), row):
                if value:
                    text(x, 590 - i * 15, value)
        if three_column_totals:
            text(40, 450, 'Total')
            text(169, 450, total)
            text(349, 450, expense_total)
            text(523, 450, '1.290,00')
        else:
            text(240, 450, 'Total')
            text(365, 450, total)
            text(deduction_position(expense_total), 450, expense_total)
        text(40, 430, 'Base INSS')
        text(200, 430, 'FGTS mês')
        text(400, 430, 'Pagamento Líquido')
        text(40, 415, '1.000,00')
        text(200, 415, '80,00')
        text(400, 415, '1.290,00')
        if note:
            text(40, 390, note)
    stream = '\n'.join(commands).encode('ascii')
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
        b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        f'<< /Length {len(stream)} >>\nstream\n'.encode() + stream + b'\nendstream',
    ]
    data = b'%PDF-1.4\n'
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n'
    data += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    data += f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    path.write_bytes(data)
    return path


@pytest.mark.parametrize('centered', [False, True])
def test_payroll_columns_and_metadata(tmp_path: Path, centered: bool) -> None:
    path = _pdf(tmp_path / 'Accenture.pdf', centered=centered,
                reference='03/26' if centered else '03/2026')
    entries = parse_file(str(path))
    assert len(entries) == 9
    by_code = {entry.codigo: entry for entry in entries}
    assert by_code['1000'].valor == 1000
    assert by_code['1000'].categoria == 'Salário'
    assert by_code['3026'].categoria == 'Bônus'
    assert by_code['3300'].categoria == 'Anuênio'
    assert by_code['/314'].categoria == 'INSS'
    assert by_code['/401'].irrf == 50
    assert by_code['71B0'].categoria == 'Plano de Saúde (Dental)'
    assert by_code['7600'].categoria == 'Previdência'
    assert by_code['X999'].categoria == 'Outros'
    assert by_code['X999'].discriminacao == 'Evento especial'
    assert sum(e.rendimento for e in entries) == 1500
    assert sum(e.valor for e in entries if e.tipo_movimento == 'Despesa') == 210
    assert all(e.rendimento == 0 for e in entries if e.tipo_movimento == 'Despesa')
    summary = next(e for e in entries if e.codigo == 'RESUMO')
    assert (summary.tipo_movimento, summary.categoria, summary.valor) == (
        'Receita', 'Salário', 1290,
    )
    assert not summary.informativo
    assert all(e.informativo for e in entries if e.codigo != 'RESUMO')
    assert all(e.competencia == '2026-03' and e.ano_calendario == 2026 for e in entries)
    assert all(e.nome_contribuinte == 'PESSOA DE TESTE' for e in entries)
    assert all(e.instituicao == 'EMPRESA EXEMPLO LTDA' for e in entries)


def test_payroll_three_column_totals_extracts_early_competence_and_cpf(
    tmp_path: Path,
) -> None:
    path = _pdf(
        tmp_path / 'folha.pdf', reference='01/2026', cpf='123.456.789-10',
        three_column_totals=True,
    )
    entries = parse_file(str(path))

    assert entries
    assert {entry.competencia for entry in entries} == {'2026-01'}
    assert {entry.cpf_contribuinte for entry in entries} == {'123.456.789-10'}
    summary = next(entry for entry in entries if entry.codigo == 'RESUMO')
    assert (summary.valor, summary.categoria, summary.informativo) == (
        1290, 'Salário', False,
    )


def test_payroll_classifies_income_and_deduction_categories_by_column(tmp_path: Path) -> None:
    rows = [
        ('1000', 'Salário', '', '1.000,00', ''),
        ('3026', 'Bônus', '', '300,00', ''),
        ('3300', 'Férias', '', '200,00', ''),
        ('2000', 'Adiantamento', '', '100,00', ''),
        ('/314', 'INSS', '', '', '100,00'),
    ]
    path = _pdf(
        tmp_path / 'folha.pdf',
        payroll_rows=rows,
        total='1.600,00',
        expense_total='100,00',
    )

    entries = parse_file(str(path))
    movement_by_category = {entry.categoria: entry.tipo_movimento for entry in entries}

    assert movement_by_category == {
        'Salário': 'Receita',
        'Bônus': 'Receita',
        'Férias': 'Receita',
        'Adiantamento': 'Receita',
        'INSS': 'Despesa',
    }


def test_payroll_distinguishes_provisions_and_explicit_deductions(tmp_path: Path) -> None:
    rows = [
        ('1000', 'Salário', '', '1.000,00', ''),
        ('3026', 'Bônus', '', '300,00', ''),
        ('3300', 'Férias', '', '200,00', ''),
        ('2000', 'Adiantamento', '', '100,00', ''),
        ('P001', 'Prov Contr. INSS rec. leg', '', '50,00', ''),
        ('/314', 'Contr. INSS Remuneração', '', '', '100,00'),
        ('B001', 'Desconto Celebrating perf', '', '', '10,00'),
        ('F001', 'Férias - imp', '', '', '20,00'),
        ('A001', 'Adiantamento pago', '', '', '30,00'),
    ]
    path = _pdf(
        tmp_path / 'folha.pdf',
        payroll_rows=rows,
        total='1.650,00',
        expense_total='160,00',
    )

    entries = parse_file(str(path))
    result_by_description = {
        entry.discriminacao: (entry.categoria, entry.tipo_movimento)
        for entry in entries if entry.codigo != 'RESUMO'
    }

    assert result_by_description == {
        'Salário': ('Salário', 'Receita'),
        'Bônus': ('Bônus', 'Receita'),
        'Férias': ('Férias', 'Receita'),
        'Adiantamento': ('Adiantamento', 'Receita'),
        'Prov Contr. INSS rec. leg': ('Provisão de INSS', 'Receita'),
        'Contr. INSS Remuneração': ('INSS', 'Despesa'),
        'Desconto Celebrating perf': ('Desconto de Bônus', 'Despesa'),
        'Férias - imp': ('Imposto sobre Férias', 'Despesa'),
        'Adiantamento pago': ('Desconto de Adiantamento', 'Despesa'),
    }


def test_payroll_config_consolidates_advance_with_net_income(tmp_path: Path) -> None:
    deduction_rows = [
        ('1000', 'Salário', '', '1.000,00', ''),
        ('F001', 'Fé - imp-leg', '', '', '20,00'),
        ('I001', 'INSS desc. férias - leg', '', '', '30,00'),
        ('A001', 'DESCONTO ADIANTAMENTO QUINZENAL', '', '', '40,00'),
        ('A002', 'Adiantamento pago', '', '', '25,00'),
    ]
    deduction_path = _pdf(
        tmp_path / 'descontos.pdf',
        payroll_rows=deduction_rows,
        total='1.000,00',
        expense_total='115,00',
    )
    income_path = _pdf(
        tmp_path / 'ferias.pdf',
        payroll_rows=[('F002', 'Fé - imp-leg', '', '50,00', '')],
        total='50,00',
        expense_total='0,00',
    )
    payroll_config = load_config()['payroll']

    entries, errors, processed, total = _parse_file_map(
        {'descontos.pdf': str(deduction_path), 'ferias.pdf': str(income_path)},
        payroll_config=payroll_config,
    )

    assert errors == []
    assert (processed, total) == (2, 2)
    assert {entry.discriminacao for entry in entries if entry.codigo != 'RESUMO'} == {
        'Salário',
        'DESCONTO ADIANTAMENTO QUINZENAL',
        'Adiantamento pago',
        'Fé - imp-leg',
    }
    advance = next(entry for entry in entries
                   if entry.discriminacao == 'DESCONTO ADIANTAMENTO QUINZENAL')
    assert (advance.tipo_movimento, advance.categoria, advance.informativo) == (
        'Despesa', 'Desconto de Adiantamento', True,
    )
    advance_payment = next(entry for entry in entries
                           if entry.discriminacao == 'Adiantamento pago')
    assert (advance_payment.tipo_movimento, advance_payment.categoria,
            advance_payment.informativo) == (
        'Despesa', 'Desconto de Adiantamento', True,
    )
    holiday = next(entry for entry in entries if entry.discriminacao == 'Fé - imp-leg')
    assert (holiday.tipo_movimento, holiday.categoria, holiday.informativo) == (
        'Receita', 'Férias', True,
    )
    summaries = [entry for entry in entries if entry.codigo == 'RESUMO']
    assert sum(entry.valor for entry in summaries) == 1000
    assert all(entry.tipo_movimento == 'Receita' and not entry.informativo
               for entry in summaries)
    assert sum(entry.valor for entry in entries
               if entry.tipo_movimento == 'Despesa' and entry.informativo) == 65


@pytest.mark.parametrize('title', [
    'CONTRACHEQUE', 'HOLERITE', 'DEMONSTRATIVO DE PAGAMENTO',
    'EMPRESA EXEMPLO - RECIBO DE PAGAMENTO',
])
def test_payroll_title_variants(tmp_path: Path, title: str) -> None:
    entries = parse_file(str(_pdf(tmp_path / 'folha.pdf', title=title)))
    assert len(entries) == 9
    assert sum(e.valor for e in entries
               if e.tipo_movimento == 'Receita' and not e.informativo) == 1290


@pytest.mark.parametrize(('kwargs', 'error'), [
    ({'total': '1.600,00'}, 'diverge'),
    ({'reference': 'sem data'}, 'competência'),
    ({'blank': True}, 'OCR'),
])
def test_payroll_rejects_unreliable_extraction(tmp_path: Path, kwargs: dict, error: str) -> None:
    path = _pdf(tmp_path / 'folha.pdf', **kwargs)
    with pytest.raises(ValueError, match=error):
        parse_file(str(path))


@pytest.mark.parametrize(('description', 'category'), [
    ('1ª parcela 13º salário', '13º Salário'),
    ('Pagamento PPR', 'PLR/PPR'),
    ('Férias', 'Férias'),
])
def test_payroll_special_payments(tmp_path: Path, description: str, category: str) -> None:
    path = _pdf(tmp_path / 'pagamento.pdf', bonus_description=description)
    entries = parse_file(str(path))
    entry = next(e for e in entries if e.codigo == '3026')
    assert entry.categoria == category
    assert entry.tipo_movimento == 'Receita'
    assert entry.valor == 300


def test_payroll_zip_to_workbook(tmp_path: Path) -> None:
    first = _pdf(tmp_path / 'mensal.pdf')
    second = _pdf(tmp_path / 'Accenture.pdf', centered=True)
    archive = tmp_path / 'folhas.zip'
    with zipfile.ZipFile(archive, 'w') as zf:
        for path in (first, second):
            zf.write(path, path.name)
    extracted = extract_zip(str(archive))
    try:
        entries, errors, processed, total = _parse_file_map(extracted)
    finally:
        for path in extracted.values():
            Path(path).unlink()
        Path(next(iter(extracted.values()))).parent.rmdir()
    assert not errors
    assert processed == total == 2
    assert len(entries) == 18
    assert validate_single_taxpayer(entries)[0]
    assert _build_para_irpf_df(_entries_to_df(entries)).empty
    assert _build_totais_df(_entries_to_df(entries)).empty
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(entries, str(output))
    workbook = load_workbook(output)
    try:
        ws = workbook['Contracheques']
        detail_header = [cell.value for cell in ws[1]]
        assert detail_header[-1] == 'Informativo'
        summary_header_row = next(
            row for row in ws.iter_rows(min_row=2, values_only=True)
            if row[0] == 'Competência'
        )
        summary_row_number = next(
            row_idx for row_idx in range(2, ws.max_row + 1)
            if ws.cell(row=row_idx, column=1).value == 'Competência'
        )
        assert list(summary_header_row[:5]) == [
            'Competência', 'Instituição', 'Recebido (líquido + adiantamento)',
            'Descontos (informativos)', 'CNPJ',
        ]
        assert [ws.cell(row=summary_row_number + 1, column=c).value
                for c in range(1, 6)] == [
            '2026-03', 'EMPRESA EXEMPLO LTDA', 2580, 420, '00.000.000/0001-00',
        ]
        assert workbook['Dados Brutos'].cell(row=1, column=23).value == 'Valor Rubrica'
        assert not any('Contracheque -' in str(cell.value)
                       for row in workbook['Para IRPF'] for cell in row)
    finally:
        workbook.close()
    dashboard = tmp_path / 'dashboard.html'
    generate_dashboard_html(entries, str(dashboard))
    html = dashboard.read_text(encoding='utf-8')
    from html.parser import HTMLParser

    class PayrollTable(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.inside = False
            self.rows = 0
            self.cells: list[str] = []

        def handle_starttag(self, tag: str, attrs: list) -> None:
            if tag == 'table' and ('id', 'table-contracheques') in attrs:
                self.inside = True
            if self.inside and tag == 'tr':
                self.rows += 1

        def handle_endtag(self, tag: str) -> None:
            if tag == 'table':
                self.inside = False

        def handle_data(self, data: str) -> None:
            if self.inside:
                self.cells.append(data.strip())

    table = PayrollTable()
    table.feed(html)
    assert table.rows == 18
    assert 'Despesa' in table.cells
    assert '2026-03' in table.cells
    assert 'R$ 20,00' in table.cells
    assert 'R$ 2.580,00' in html
    assert 'Rendimentos de informes' in html


@pytest.fixture
def annual_and_payroll(tmp_path: Path) -> list[Entry]:
    path = _pdf(tmp_path / 'mensal.pdf', salary_code='01')
    payroll = parse_file(str(path))
    annual = Entry(
        arquivo='anual.pdf', instituicao='EMPRESA EXEMPLO LTDA',
        cnpj_instituicao='00.000.000/0001-00', ano_calendario=2026,
        secao='Rendimentos Tributáveis PJ', grupo='', grupo_desc='',
        codigo='01', codigo_desc='Rendimentos anuais', rendimento=12000, irrf=1200,
        nome_contribuinte='PESSOA DE TESTE',
    )
    return [annual, *payroll]


def test_dashboard_separates_annual_and_monthly_income(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html(annual_and_payroll, str(output))
    html = output.read_text(encoding='utf-8')

    assert 'R$ 13.500,00' not in html
    assert 'R$ 12.000,00' in html
    assert 'R$ 1.290,00' in html
    assert 'Rendimentos de informes' in html
    assert 'Recebido líquido dos contracheques' in html


def test_dashboard_groups_payroll_categories_and_renders_separate_charts(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    advance = Entry(
        arquivo='mensal.pdf', instituicao='EMPRESA EXEMPLO LTDA',
        cnpj_instituicao='00.000.000/0001-00', ano_calendario=2026,
        secao='Contracheque - Proventos', grupo='', grupo_desc='',
        codigo='2000', codigo_desc='Adiantamento', categoria='Adiantamento',
        tipo_movimento='Receita', valor=100, competencia='2026-03',
    )
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html([*annual_and_payroll, advance], str(output))
    html = output.read_text(encoding='utf-8')

    assert 'Dados Brutos' in html
    assert 'Dados Agrupados' in html
    assert 'chartPayrollIncome' in html
    assert 'chartPayrollExpense' in html
    assert re.search(
        r'<td>Salário \+ Adiantamento</td>\s*'
        r'<td class="currency">R\$ 1\.290,00</td>',
        html,
    )
    assert re.search(
        r'<td>IRRF</td>\s*<td class="currency">R\$ 50,00</td>',
        html,
    )
    assert re.search(
        r'<td>Previdência</td>\s*<td class="currency">R\$ 30,00</td>',
        html,
    )


def test_dashboard_uses_cpf_from_later_entry_when_first_has_none(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    first = annual_and_payroll[0]
    later = replace(
        first, arquivo='mensal.pdf', nome_contribuinte='',
        cpf_contribuinte='123.456.789-10',
    )
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html([first, later], str(output))

    html = output.read_text(encoding='utf-8')
    assert '123.456.789-10' in html
    assert 'Não informado' not in html


def test_dashboard_annual_only_keeps_income_total(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html(annual_and_payroll[:1], str(output))
    html = output.read_text(encoding='utf-8')
    assert 'R$ 12.000,00' in html
    assert 'Proventos de contracheques' not in html


def test_workbook_separates_annual_and_monthly_income(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(annual_and_payroll, str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        totals = list(workbook['Totais'].values)
        total_row = next(row for row in totals if row[0] == 'TOTAL')
        assert total_row[7] == 12000
        assert total_row[8] == 1200
        payroll_rows = list(workbook['Contracheques'].values)
        assert any(row[:4] == ('2026-03', 'EMPRESA EXEMPLO LTDA', 1290, 210)
                   for row in payroll_rows)
    finally:
        workbook.close()
    sheets_totals = _build_totais_df(_entries_to_df(annual_and_payroll))
    assert sheets_totals['Total Rendimentos'].sum() == 12000
    assert sheets_totals['Total IRRF'].sum() == 1200
    assert not sheets_totals['Seção'].str.startswith('Contracheque').any()


def test_payroll_separates_companies_with_cnpj_on_another_line(tmp_path: Path) -> None:
    first = _pdf(tmp_path / 'primeira.pdf', company='EMPRESA ALFA LTDA',
                 cnpj='00.000.000/0001-00', separate_cnpj=True)
    second = _pdf(tmp_path / 'segunda.pdf', company='EMPRESA BETA LTDA',
                  cnpj='11.111.111/0001-11', separate_cnpj=True)
    entries = parse_file(str(first)) + parse_file(str(second))

    assert {(e.instituicao, e.cnpj_instituicao) for e in entries} == {
        ('EMPRESA ALFA LTDA', '00.000.000/0001-00'),
        ('EMPRESA BETA LTDA', '11.111.111/0001-11'),
    }

    output = tmp_path / 'resultado.xlsx'
    write_xlsx(entries, str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        rows = list(workbook['Contracheques'].values)
        for company in ('EMPRESA ALFA LTDA', 'EMPRESA BETA LTDA'):
            assert any(row[:4] == ('2026-03', company, 1290, 210) for row in rows)
    finally:
        workbook.close()


def test_payroll_groups_same_name_by_cnpj(tmp_path: Path) -> None:
    first = _pdf(tmp_path / 'primeira.pdf', cnpj='00.000.000/0001-00')
    second = _pdf(tmp_path / 'segunda.pdf', cnpj='11.111.111/0001-11')
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(parse_file(str(first)) + parse_file(str(second)), str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        rows = list(workbook['Contracheques'].values)
        summaries = [row for row in rows if row[0] == '2026-03']
        assert len(summaries) == 2
        assert {row[4] for row in summaries} == {
            '00.000.000/0001-00', '11.111.111/0001-11',
        }
        assert all(row[2:4] == (1290, 210) for row in summaries)
    finally:
        workbook.close()


def test_payroll_reads_name_on_same_line_as_label(tmp_path: Path) -> None:
    path = _pdf(tmp_path / 'folha.pdf', same_line_name=True)
    entries = parse_file(str(path))
    assert {e.nome_contribuinte for e in entries} == {'PESSOA DE TESTE'}


def test_payroll_reads_reference_on_same_line_as_label(tmp_path: Path) -> None:
    path = _pdf(tmp_path / 'folha.pdf', same_line_reference=True)
    entries = parse_file(str(path))
    assert {e.competencia for e in entries} == {'2026-03'}


def test_dashboard_does_not_merge_payroll_and_irpf_codes(
    tmp_path: Path, annual_and_payroll: list[Entry],
) -> None:
    playwright = pytest.importorskip('playwright.sync_api')
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html(annual_and_payroll, str(output))
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route('https://**/*', lambda route: route.abort())
            page.goto(output.as_uri(), wait_until='domcontentloaded')
            rows = page.locator('#tbody-totais tr').all_text_contents()
            subtotals = page.locator('#tfoot-brutos tr').all_text_contents()
            page.locator('#dados-brutos input[data-col="secao"]').fill('Contracheque - Proventos')
            filtered_subtotals = page.locator('#tfoot-brutos tr').all_text_contents()
        finally:
            browser.close()

    annual_rows = [row for row in rows if 'Rendimentos anuais' in row]
    assert len(annual_rows) == 1
    assert '12.000,00' in annual_rows[0]
    assert '13.000,00' not in annual_rows[0]
    assert len(subtotals) == 2
    assert '12.000,00' in subtotals[0]
    assert '1.290,00' in subtotals[1]
    assert '0,00' in filtered_subtotals[0]
    assert '0,00' in filtered_subtotals[1]


def test_payroll_dashboard_filters_and_sorts_each_raw_column(tmp_path: Path) -> None:
    playwright = pytest.importorskip('playwright.sync_api')
    entries = [
        Entry(
            arquivo=filename, instituicao=institution, cnpj_instituicao='00.000.000/0000-00',
            ano_calendario=2026, secao='Contracheque', grupo='', grupo_desc='',
            codigo=code, codigo_desc=category, competencia=month, tipo_movimento=movement,
            categoria=category, discriminacao=description, valor=value,
            rendimento=value if movement == 'Receita' else 0,
        )
        for filename, institution, month, movement, category, code, description, value in [
            ('zeta.pdf', 'Zeta', '2026-03', 'Receita', 'Salário', '3', 'Zeta', 1000),
            ('alfa.pdf', 'Alfa', '2026-01', 'Despesa', 'INSS', '1', 'Alfa', 2),
            ('beta.pdf', 'Beta', '2026-02', 'Receita', 'Bônus', '2', 'Beta', 10),
        ]
    ]
    output = tmp_path / 'dashboard.html'
    generate_dashboard_html(entries, str(output))

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.route('https://**/*', lambda route: route.abort())
            page.goto(output.as_uri(), wait_until='domcontentloaded')
            page.locator('#dashboard-tabs a[onclick*="contracheques"]').click()
            assert '🧾 Contracheques' in page.locator(
                '#dashboard-tabs a[onclick*="contracheques"]'
            ).inner_text()
            table = page.locator('#table-contracheques')
            headers = table.locator('th.sortable')
            assert headers.evaluate_all('(items) => items.map(item => item.dataset.col)') == [
                'instituicao', 'competencia', 'tipo_movimento', 'categoria',
                'codigo', 'discriminacao', 'valor', 'arquivo',
            ]
            cases = [
                ('instituicao', 'ALFA', ['Alfa', 'Beta', 'Zeta']),
                ('competencia', '2026-01', ['2026-01', '2026-02', '2026-03']),
                ('tipo_movimento', 'despesa', ['Despesa', 'Receita', 'Receita']),
                ('categoria', 'inss', ['Bônus', 'INSS', 'Salário']),
                ('codigo', '1', ['1', '2', '3']),
                ('discriminacao', 'alfa', ['Alfa', 'Beta', 'Zeta']),
                ('valor', '<10', ['R$ 2,00', 'R$ 10,00', 'R$ 1.000,00']),
                ('arquivo', 'alfa.pdf', ['alfa.pdf', 'beta.pdf', 'zeta.pdf']),
            ]
            for index, (column, filter_value, ascending) in enumerate(cases):
                header = table.locator(f'th.sortable[data-col="{column}"]')
                cells = table.locator(f'tbody tr:not([hidden]) td:nth-child({index + 1})')
                header.click()
                assert cells.all_text_contents() == ascending
                assert header.get_attribute('aria-sort') == 'ascending'
                header.click()
                assert cells.all_text_contents() == ascending[::-1]
                assert header.get_attribute('aria-sort') == 'descending'
                field = table.locator(f'input[data-col="{column}"]')
                field.fill(filter_value)
                assert cells.count() == 1
                field.fill('')

            table.locator('input[data-col="tipo_movimento"]').fill('receita')
            table.locator('input[data-col="valor"]').fill('>=1.000,00')
            assert table.locator('tbody tr:not([hidden])').count() == 1
            assert 'zeta.pdf' in table.locator('tbody tr:not([hidden])').inner_text()
            table.locator('input[data-col="arquivo"]').fill('inexistente')
            assert 'Nenhum resultado' in table.locator('tbody tr:not([hidden])').inner_text()
            table.locator('input[data-col="arquivo"]').fill('')
            assert table.locator('tbody tr:not([hidden])').count() == 1
            assert 'R$ 1.008,00' in page.locator('#contracheques > p').first.inner_text()
            page.locator('#dashboard-tabs a[onclick*="dados-brutos"]').click()
            page.locator('#dados-brutos input[data-col="rendimento"]').fill('>=1.000,00')
            assert page.locator('#tbody-brutos tr').count() == 1
            assert 'zeta.pdf' in page.locator('#tbody-brutos').inner_text()
            page.locator('#dashboard-tabs a[onclick*="contracheques"]').click()
            assert table.locator('tbody tr:not([hidden])').count() == 1
            header = headers.first
            header.focus()
            header.press('Enter')
            assert header.get_attribute('aria-sort') == 'ascending'
            header.press('Space')
            assert header.get_attribute('aria-sort') == 'descending'
        finally:
            browser.close()


@pytest.mark.parametrize('mention', [
    '',
    'Consulte seu contracheque para mais detalhes.',
    'CONTRACHEQUE: consulte os recibos mensais para mais detalhes.',
])
@pytest.mark.parametrize('title', [
    'COMPROVANTE DE RENDIMENTOS',
    'RELATÓRIO - COMPROVANTE DE RENDIMENTOS',
])
def test_annual_report_with_payroll_mention_is_not_a_payslip(
    monkeypatch: pytest.MonkeyPatch, mention: str, title: str,
) -> None:
    annual_text = (
        f'{title}\n'
        'CNPJ: 00.000.000/0001-00 RAZÃO SOCIAL / NOME: EMPRESA EXEMPLO\n'
        '3 - RENDIMENTOS TRIBUTÁVEIS\n'
        '01 - TOTAL DOS RENDIMENTOS 12.000,00\n'
        f'{mention}'
    )
    page = SimpleNamespace(
        extract_text=lambda: annual_text,
        extract_tables=lambda: [],
        extract_words=lambda: [],
    )
    document = MagicMock()
    document.__enter__.return_value.pages = [page]
    monkeypatch.setattr('src.parser.pdfplumber.open', lambda _: document)

    entries = parse_file('informe.pdf')
    assert any(e.secao == 'Rendimentos Tributáveis PJ' and e.valor_2025 == 12000
               for e in entries)
    assert all(not e.tipo_movimento for e in entries)


@pytest.fixture
def unformatted_cnpj_entries(tmp_path: Path) -> list[Entry]:
    first = _pdf(tmp_path / 'primeira.pdf', cnpj='00000000000100')
    second = _pdf(tmp_path / 'segunda.pdf', cnpj='11111111000111')
    return parse_file(str(first)) + parse_file(str(second))


def test_payroll_reads_unformatted_cnpjs(unformatted_cnpj_entries: list[Entry]) -> None:
    assert {re.sub(r'\D', '', e.cnpj_instituicao) for e in unformatted_cnpj_entries} == {
        '00000000000100', '11111111000111',
    }


def test_payroll_groups_by_unformatted_cnpj(
    tmp_path: Path, unformatted_cnpj_entries: list[Entry],
) -> None:
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(unformatted_cnpj_entries, str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        rows = [row for row in workbook['Contracheques'].values if row[0] == '2026-03']
        assert len(rows) == 2
        assert {re.sub(r'\D', '', row[4] or '') for row in rows} == {
            '00000000000100', '11111111000111',
        }
        assert all(row[2:4] == (1290, 210) for row in rows)
    finally:
        workbook.close()


def test_payroll_groups_formatted_and_unformatted_same_cnpj(tmp_path: Path) -> None:
    first = _pdf(tmp_path / 'primeira.pdf', cnpj='00.000.000/0001-00')
    second = _pdf(tmp_path / 'segunda.pdf', cnpj='00000000000100')
    entries = parse_file(str(first)) + parse_file(str(second))
    assert {e.cnpj_instituicao for e in entries} == {'00.000.000/0001-00'}
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(entries, str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        rows = [row for row in workbook['Contracheques'].values if row[0] == '2026-03']
        assert len(rows) == 1
        assert rows[0][2:4] == (2580, 420)
        assert rows[0][4] == '00.000.000/0001-00'
    finally:
        workbook.close()


@pytest.fixture
def long_employee_id_entries(tmp_path: Path) -> list[Entry]:
    first = _pdf(tmp_path / 'primeira.pdf', employee_id='11111111111')
    second = _pdf(tmp_path / 'segunda.pdf', employee_id='22222222222')
    return parse_file(str(first)) + parse_file(str(second))


def test_payroll_does_not_treat_employee_id_as_cpf(long_employee_id_entries: list[Entry]) -> None:
    assert all(not e.cpf_contribuinte for e in long_employee_id_entries)


def test_payroll_employee_ids_do_not_cause_taxpayer_conflict(
    long_employee_id_entries: list[Entry],
) -> None:
    assert validate_single_taxpayer(long_employee_id_entries)[0]


@pytest.mark.parametrize(('cpf', 'expected'), [
    ('000.000.000-00', '000.000.000-00'),
    ('00000000000', '000.000.000-00'),
    ('000.***.***-00', '000.***.***-00'),
])
def test_payroll_reads_explicit_cpf_with_long_employee_id(
    tmp_path: Path, cpf: str, expected: str,
) -> None:
    path = _pdf(tmp_path / 'folha.pdf', employee_id='11111111111', cpf=cpf)
    entries = parse_file(str(path))
    assert {e.cpf_contribuinte for e in entries} == {expected}


@pytest.mark.parametrize(('discount_x', 'right_aligned'), [(455, False), (480, True)])
def test_payroll_reads_right_aligned_deductions(
    tmp_path: Path, discount_x: int, right_aligned: bool,
) -> None:
    path = _pdf(tmp_path / 'folha.pdf', discount_x=discount_x,
                right_align_deductions=right_aligned)
    entries = parse_file(str(path))
    assert sum(e.valor for e in entries
               if e.tipo_movimento == 'Receita' and e.informativo) == 1500
    assert sum(e.valor for e in entries
               if e.tipo_movimento == 'Receita' and not e.informativo) == 1290
    assert sum(e.valor for e in entries if e.tipo_movimento == 'Despesa') == 210
    assert next(e for e in entries if e.codigo == '/314').tipo_movimento == 'Despesa'


def test_payroll_reads_name_under_adjacent_header(tmp_path: Path) -> None:
    path = _pdf(tmp_path / 'folha.pdf', adjacent_name_header=True)
    entries = parse_file(str(path))
    assert {e.nome_contribuinte for e in entries} == {'PESSOA DE TESTE'}


@pytest.mark.parametrize('note', [
    '',
    pytest.param(
        'Consulte seu comprovante de rendimentos anual.',
        marks=pytest.mark.xfail(
            strict=True, raises=AssertionError,
            reason='A menção ao comprovante desvia o contracheque para o parser anual.',
        ),
    ),
])
def test_payroll_with_annual_report_mention_remains_payroll(tmp_path: Path, note: str) -> None:
    path = _pdf(tmp_path / 'folha.pdf', company_header='RAZAO SOCIAL / NOME', note=note)
    entries = parse_file(str(path))
    assert len(entries) == 9
    assert sum(e.valor for e in entries
               if e.tipo_movimento == 'Receita' and e.informativo) == 1500
    assert sum(e.valor for e in entries
               if e.tipo_movimento == 'Receita' and not e.informativo) == 1290
    assert sum(e.valor for e in entries if e.tipo_movimento == 'Despesa') == 210


@pytest.mark.parametrize('note', [
    '',
    pytest.param(
        'CONTRACHEQUE: consulte seus recibos mensais.\n',
        marks=pytest.mark.xfail(
            strict=True, raises=ValueError,
            reason='Uma seção de contracheque desvia o informe para o parser de folha.',
        ),
    ),
])
def test_accenture_annual_report_with_payroll_mention(
    monkeypatch: pytest.MonkeyPatch, note: str,
) -> None:
    annual_text = 'INFORME DE RENDIMENTOS\n1. Total dos rendimentos 12.345,67\n' + note
    expected = parse_accenture('Accenture.pdf', [annual_text], [[]])
    assert expected
    page = SimpleNamespace(
        extract_text=lambda: annual_text,
        extract_tables=lambda: [],
        extract_words=lambda: [],
    )
    document = MagicMock()
    document.__enter__.return_value.pages = [page]
    monkeypatch.setattr('src.parser.pdfplumber.open', lambda _: document)

    try:
        entries = parse_file('Accenture.pdf')
    except ValueError as exc:
        assert 'competência não identificada' in str(exc)
        raise
    assert entries == expected


@pytest.fixture
def fourteen_digit_employee_id_entries(tmp_path: Path) -> list[Entry]:
    first = _pdf(tmp_path / 'primeira.pdf',
                 title='RECIBO DE PAGAMENTO MATRICULA: 12345678901234')
    second = _pdf(tmp_path / 'segunda.pdf')
    return parse_file(str(first)) + parse_file(str(second))


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason='Uma matrícula de 14 dígitos anterior ao CNPJ é confundida com o empregador.',
)
def test_payroll_does_not_treat_employee_id_as_cnpj(
    fourteen_digit_employee_id_entries: list[Entry],
) -> None:
    assert {(e.instituicao, e.cnpj_instituicao) for e in fourteen_digit_employee_id_entries} == {
        ('EMPRESA EXEMPLO LTDA', '00.000.000/0001-00'),
    }


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason='A matrícula confundida com CNPJ separa o mesmo empregador no resumo.',
)
def test_payroll_employee_id_does_not_split_employer_summary(
    tmp_path: Path, fourteen_digit_employee_id_entries: list[Entry],
) -> None:
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(fourteen_digit_employee_id_entries, str(output))
    workbook = load_workbook(output, data_only=True)
    try:
        rows = [row for row in workbook['Contracheques'].values if row[0] == '2026-03']
        assert len(rows) == 1
        assert rows[0][1:5] == (
            'EMPRESA EXEMPLO LTDA', 2580, 420, '00.000.000/0001-00',
        )
    finally:
        workbook.close()


@pytest.fixture
def full_name_header_entries(tmp_path: Path) -> list[Entry]:
    first = _pdf(tmp_path / 'primeira.pdf', full_name_header=True)
    second = _pdf(tmp_path / 'segunda.pdf')
    return parse_file(str(first)) + parse_file(str(second))


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason='O cabeçalho Nome Completo faz o parser truncar o nome do contribuinte.',
)
def test_payroll_reads_full_name_header(full_name_header_entries: list[Entry]) -> None:
    assert {e.nome_contribuinte for e in full_name_header_entries} == {'PESSOA DE TESTE'}


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason='O nome truncado gera conflito entre contracheques do mesmo contribuinte.',
)
def test_payroll_full_name_header_does_not_cause_taxpayer_conflict(
    full_name_header_entries: list[Entry],
) -> None:
    assert validate_single_taxpayer(full_name_header_entries)[0]


@pytest.mark.xfail(
    strict=True, raises=AssertionError,
    reason='CPFs mascarado e completo compatíveis são comparados como textos diferentes.',
)
def test_payroll_masked_cpf_matches_full_cpf(tmp_path: Path) -> None:
    masked = _pdf(tmp_path / 'mascarado.pdf', cpf='000.***.***-00')
    full = _pdf(tmp_path / 'completo.pdf', cpf='000.123.456-00')
    entries = parse_file(str(masked)) + parse_file(str(full))
    assert {e.cpf_contribuinte for e in entries} == {'000.***.***-00', '000.123.456-00'}
    assert validate_single_taxpayer(entries)[0]


@pytest.mark.parametrize('masked_cpf', ['001.***.***-00', '000.***.***-01'])
def test_payroll_masked_cpf_still_detects_incompatible_cpf(
    tmp_path: Path, masked_cpf: str,
) -> None:
    masked = _pdf(tmp_path / 'mascarado.pdf', cpf=masked_cpf)
    full = _pdf(tmp_path / 'completo.pdf', cpf='000.123.456-00')
    entries = parse_file(str(masked)) + parse_file(str(full))
    is_valid, _, conflicts = validate_single_taxpayer(entries)
    assert not is_valid
    assert set(conflicts['cpf']) == {masked_cpf, '000.123.456-00'}

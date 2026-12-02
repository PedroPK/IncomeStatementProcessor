"""Contracheques sintéticos, sem dados pessoais ou documentos reais."""
from pathlib import Path
import zipfile

import pytest
from openpyxl import load_workbook

from src.extractor import extract_zip
from src.dashboard_generator import generate_dashboard_html
from src.main import _parse_file_map, validate_single_taxpayer
from src.parser import parse_file
from src.sheets_writer import _build_para_irpf_df
from src.xlsx_writer import _entries_to_df, write_xlsx


def _pdf(path: Path, *, centered: bool = False, total: str = '1.500,00',
         reference: str = '03/2026', title: str = 'RECIBO DE PAGAMENTO',
         blank: bool = False, bonus_description: str = 'Bonus') -> Path:
    """Cria um PDF mínimo com texto e colunas posicionados, sem dependências extras."""
    commands: list[str] = []

    def text(x: int, y: int, value: str) -> None:
        encoded = ''.join(f'\\{b:03o}' for b in value.encode('cp1252'))
        commands.append(f'BT /F1 8 Tf {x} {y} Td ({encoded}) Tj ET')

    if not blank:
        text(40, 780, title)
        text(40, 760, 'Empresa')
        text(400, 760, 'CNPJ')
        text(40, 745, 'EMPRESA EXEMPLO LTDA')
        text(400, 745, '00.000.000/0001-00')
        if centered:
            text(40, 725, 'ID Global')
            text(150, 725, 'Nome')
            text(40, 710, '12345')
            text(150, 710, 'PESSOA DE TESTE')
        else:
            text(40, 725, 'Nome da empresa:')
            text(400, 725, 'CNPJ:')
            text(40, 710, 'EMPRESA EXEMPLO LTDA')
            text(400, 710, '00.000.000/0001-00')
            text(40, 690, 'Nome:')
            text(300, 690, 'Matrícula:')
            text(40, 675, 'PESSOA DE TESTE')
            text(300, 675, '12345')
        text(444, 650, 'Ref.' if centered else 'Referência:')
        text(505, 650, 'Dt.Pagto.')
        text(439 if centered else 444, 635, reference)
        text(500, 635, '31/03/2026')
        text(40, 610, 'Código')
        text(190 if centered else 80, 610, 'Descrição')
        text(280, 610, 'Qtde')
        text(350, 610, 'Proventos' if centered else 'Provento')
        text(460, 610, 'Descontos' if centered else 'Desconto')
        rows = [
            ('1000', 'Salário', '30,00', '1.000,00', ''),
            ('3026', bonus_description, '', '300,00', ''),
            ('3300', 'Anuênio', '7,00', '200,00', ''),
            ('/314', 'INSS', '14,00', '', '100,00'),
            ('/401', 'IRRF', '27,50', '', '50,00'),
            ('71B0', 'Plano dental', '', '', '20,00'),
            ('7600', 'Prev. PGBL', '', '', '30,00'),
            ('X999', 'Evento especial', '', '', '10,00'),
        ]
        for i, row in enumerate(rows):
            for x, value in zip((40, 80, 290, 365, 480), row):
                if value:
                    text(x, 590 - i * 15, value)
        text(240, 450, 'Total')
        text(365, 450, total)
        text(480, 450, '210,00')
        text(40, 430, 'Base INSS')
        text(200, 430, 'FGTS mês')
        text(400, 430, 'Pagamento Líquido')
        text(40, 415, '1.000,00')
        text(200, 415, '80,00')
        text(400, 415, '1.290,00')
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
    assert len(entries) == 8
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
    assert all(e.competencia == '2026-03' and e.ano_calendario == 2026 for e in entries)
    assert all(e.nome_contribuinte == 'PESSOA DE TESTE' for e in entries)
    assert all(e.instituicao == 'EMPRESA EXEMPLO LTDA' for e in entries)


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
    assert len(entries) == 16
    assert validate_single_taxpayer(entries)[0]
    assert _build_para_irpf_df(_entries_to_df(entries)).empty
    output = tmp_path / 'resultado.xlsx'
    write_xlsx(entries, str(output))
    workbook = load_workbook(output)
    try:
        ws = workbook['Contracheques']
        assert ws.max_row == 21
        assert [ws.cell(row=21, column=c).value for c in range(1, 6)] == [
            '2026-03', 'EMPRESA EXEMPLO LTDA', 3000, 420, 2580,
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
    assert table.rows == 17
    assert 'Despesa' in table.cells
    assert '2026-03' in table.cells
    assert 'R$ 20,00' in table.cells

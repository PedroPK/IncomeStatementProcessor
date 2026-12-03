"""Leitura de contracheques por posicionamento das colunas no PDF."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from typing import Any

from pdfplumber.page import Page

from src.models import Entry
from src.normalizer import clean, extract_taxpayer_info, find_cnpj, parse_brl


def _normalized(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text)
                   if not unicodedata.combining(c)).lower()


def is_payroll(text: str) -> bool:
    text = _normalized(text)
    marker = r'(?:recibo de pagamento|contracheque|holerite|demonstrativo de pagamento)'
    if re.search(rf'(?m)^\s*{marker}\b', text):
        return True
    return bool(re.search(rf'\b{marker}\b', text) and re.search(
        r'(?m)^.*\b(?:proventos?|vencimentos)\b.*\bdescontos?\b', text
    ))


def _lines(page: Page) -> list[list[dict[str, Any]]]:
    lines: list[list[dict[str, Any]]] = []
    for word in sorted(page.extract_words(), key=lambda w: (w['top'], w['x0'])):
        if not lines or abs(word['top'] - lines[-1][0]['top']) > 3:
            lines.append([])
        lines[-1].append(word)
    return [sorted(line, key=lambda w: w['x0']) for line in lines]


def _field(lines: list[list[dict[str, Any]]], labels: set[str]) -> str:
    field_labels = {'nome', 'matricula', 'cargo', 'ref.', 'referencia', 'competencia',
                    'dt.pagto.', 'cnpj', 'cpf', 'empresa'}
    for i, line in enumerate(lines):
        for j, word in enumerate(line):
            if _normalized(word['text']).rstrip(':') not in labels:
                continue
            if j + 1 < len(line) and _normalized(line[j + 1]['text']) == 'da':
                continue
            following = line[j + 1:]
            boundary = next((k for k, w in enumerate(following)
                             if w['text'].endswith(':')
                             or _normalized(w['text']) in field_labels), len(following))
            if boundary:
                return clean(' '.join(w['text'] for w in following[:boundary]))
            if i + 1 < len(lines):
                right = following[0]['x0'] if following else float('inf')
                return clean(' '.join(w['text'] for w in lines[i + 1]
                                      if word['x0'] < w['x1'] <= right + 2))
    return ''


def _category(description: str) -> str:
    text = _normalized(description)
    for pattern, category in (
        (r'\birrf\b|imposto.*renda', 'IRRF'),
        (r'\binss\b', 'INSS'),
        (r'dental|odont', 'Plano de Saúde (Dental)'),
        (r'pgbl|vgbl|previd|\bprev\.', 'Previdência'),
        (r'adiantamento', 'Adiantamento'),
        (r'\b13[oº]?\b|decimo terceiro', '13º Salário'),
        (r'\bplr\b|\bppr\b|participacao.*lucros', 'PLR/PPR'),
        (r'bonus|bonifica|premio', 'Bônus'),
        (r'celebrating.*perf', 'Bônus'),
        (r'anuenio', 'Anuênio'),
        (r'ferias|\bfer\.|\bfe\b', 'Férias'),
        (r'\bdsr\b', 'DSR'),
        (r'noturn', 'Adicional Noturno'),
        (r'horas extras|banco.*horas', 'Horas Extras'),
        (r'saude|medic|hospital', 'Plano de Saúde'),
        (r'salario|vencimento|ordenado', 'Salário'),
    ):
        if re.search(pattern, text):
            return category
    return 'Outros'


def _cnpj_in_line(line: str) -> str:
    formatted = find_cnpj(line)
    if formatted:
        return formatted
    match = re.search(r'(?<!\d)\d{14}(?!\d)', line)
    return match.group() if match else ''


def parse_payroll(filename: str, pages: list[Page]) -> list[Entry]:
    entries: list[Entry] = []
    for page_number, page in enumerate(pages, 1):
        lines = _lines(page)
        text = page.extract_text() or ''
        nome, _ = extract_taxpayer_info(text)
        nome = _field(lines, {'nome'}) or nome
        cpf_field = _field(lines, {'cpf'})
        if not cpf_field:
            cpf_match = re.search(r'\b\d{3}\.(?:\d{3}|\*+)\.(?:\d{3}|\*+)-\d{2}\b', text)
            cpf_field = cpf_match.group() if cpf_match else ''
        _, cpf = extract_taxpayer_info(cpf_field)
        company_line = next((line for line in text.splitlines() if _cnpj_in_line(line)), '')
        raw_cnpj = _cnpj_in_line(company_line)
        company = clean(company_line.split(raw_cnpj)[0]) if raw_cnpj else ''
        digits = re.sub(r'\D', '', raw_cnpj)
        cnpj = (f'{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}'
                if len(digits) == 14 else '')
        company = re.sub(r'\bCNPJ\s*:?\s*$', '', company, flags=re.IGNORECASE).strip()
        company = re.sub(r'^(?:Empresa|Nome da empresa)\s*:\s*', '', company,
                         flags=re.IGNORECASE)
        company = company or _field(lines, {'empresa'})
        reference = _field(lines, {'ref.', 'referencia', 'competencia'})
        match = re.search(r'\b(0[1-9]|1[0-2])/(\d{4}|\d{2})\b', reference)
        if not match:
            raise ValueError(f'Contracheque, página {page_number}: competência não identificada.')
        month, year = match.groups()
        year_number = int(year) + (2000 if len(year) == 2 else 0)
        competence = f'{year_number:04d}-{month}'

        header_index = next((i for i, line in enumerate(lines)
                             if any(_normalized(w['text']) in ('proventos', 'provento',
                                                               'vencimentos') for w in line)
                             and any(_normalized(w['text']) in ('descontos', 'desconto')
                                     for w in line)), None)
        if header_index is None:
            raise ValueError(f'Contracheque, página {page_number}: colunas não identificadas.')
        header = lines[header_index]
        income_x = next(w['x0'] for w in header if _normalized(w['text']) in (
            'proventos', 'provento', 'vencimentos'))
        expense_x = next(w['x0'] for w in header if _normalized(w['text']) in (
            'descontos', 'desconto'))
        description_x = next((w['x0'] for w in header
                              if _normalized(w['text']).startswith('descr')), None)
        if description_x is None or income_x >= expense_x:
            raise ValueError(f'Contracheque, página {page_number}: layout não suportado.')
        description_end = next((w['x0'] for w in header
                                if w['x0'] > description_x), income_x)
        total_line = next((line for line in lines[header_index + 1:]
                           if _normalized(' '.join(w['text'] for w in line)).startswith(
                               ('total', 'base ', 'sal. contrib.', 'dados '))), [])
        total_words = [w for w in total_line
                       if re.fullmatch(r'-?[\d.]+,\d{2}', w['text'])]
        if len(total_words) >= 2:
            if total_words[0]['x1'] >= total_words[1]['x1']:
                raise ValueError(f'Contracheque, página {page_number}: layout não suportado.')
            boundary = (total_words[0]['x1'] + total_words[1]['x1']) / 2
        else:
            boundary = (income_x + expense_x) / 2
        page_entries: list[Entry] = []
        totals: list[float] = []
        for line in lines[header_index + 1:]:
            line_text = ' '.join(w['text'] for w in line)
            if _normalized(line_text).startswith('total'):
                totals = [parse_brl(v) * (-1 if v.startswith('-') else 1)
                          for v in re.findall(r'-?[\d.]+,\d{2}', line_text)]
                break
            if _normalized(line_text).startswith(('base ', 'sal. contrib.', 'dados ')):
                break
            code = line[0]['text']
            if not re.fullmatch(r'/?[A-Za-z0-9]{2,10}', code):
                continue
            description = clean(' '.join(w['text'] for w in line
                                         if line[0]['x1'] < w['x0'] < description_end - 2))
            if not description:
                continue
            category = _category(description)
            for word in line:
                if word['x0'] < income_x - 2:
                    continue
                if not re.fullmatch(r'-?[\d.]+,\d{2}', word['text']):
                    continue
                value = parse_brl(word['text'])
                if word['text'].startswith('-'):
                    value = -value
                if not value:
                    continue
                kind = 'Despesa' if word['x1'] >= boundary else 'Receita'
                page_entries.append(Entry(
                    arquivo=filename, instituicao=company or cnpj or 'Empregador',
                    cnpj_instituicao=cnpj, ano_calendario=year_number,
                    secao='Contracheque - ' + ('Descontos' if kind == 'Despesa' else 'Proventos'),
                    grupo='', grupo_desc='', codigo=code, codigo_desc=category,
                    nome_contribuinte=nome, cpf_contribuinte=cpf,
                    fonte_pagadora=company, cnpj_fonte=cnpj,
                    discriminacao=description, competencia=competence,
                    tipo_movimento=kind, categoria=category, valor=value,
                    rendimento=value if kind == 'Receita' else 0.0,
                    irrf=value if kind == 'Despesa' and category == 'IRRF' else 0.0,
                    observacao='Contracheque mensal; não substitui o informe anual de IRPF.',
                ))
        if not page_entries:
            raise ValueError(f'Contracheque, página {page_number}: nenhuma rubrica extraída.')
        if len(totals) < 2:
            raise ValueError(f'Contracheque, página {page_number}: totais não identificados.')
        for kind, expected in zip(('Receita', 'Despesa'), totals[:2]):
            actual = sum((Decimal(str(e.valor)) for e in page_entries
                          if e.tipo_movimento == kind), Decimal('0'))
            if abs(actual - Decimal(str(expected))) > Decimal('0.01'):
                raise ValueError(
                    f'Contracheque, página {page_number}: total de {kind.lower()} '
                    'diverge das rubricas extraídas; revise o layout do PDF.'
                )
        entries.extend(page_entries)
    return entries

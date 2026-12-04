# Quick Start — Income Statement Processor

## Requisitos

- Python 3.11+
- pip

## 1. Preparar o ambiente

No diretório raiz do projeto, execute:

**Windows (PowerShell):**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS/Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

## 2. Preparar os arquivos

Coloque um arquivo ZIP com os PDFs ou o XLSX na pasta `input/`.

## 3. Executar a aplicação

**Windows:**

```powershell
python -m src.main
```

**macOS/Linux:**

```bash
python3 -m src.main
```

A interface web será aberta em `http://127.0.0.1:8765`.

Para executar sem abrir o navegador:

```powershell
python -m src.main --no-browser
```

Na interface, escolha uma das opções:

1. Processar o arquivo disponível em `input/`.
2. Enviar um PDF ou ZIP por arrastar e soltar.

### Contracheques mensais

1. Selecione **Arrastar PDF(s) ou ZIP com PDF(s)** e envie um ou mais PDFs ou um
   ZIP contendo apenas contracheques; alternativamente, coloque o ZIP em `input/`.
2. Clique em **Processar** e acompanhe o progresso e eventuais avisos por arquivo.
3. Ao concluir, abra a aba **Contracheques** no dashboard ou na planilha gerada.

![Seleção de ZIP com contracheques fictícios](screenshots/contracheque_upload.png)

![Detalhes dos contracheques no dashboard com dados fictícios](screenshots/contracheque_dashboard.png)

A leitura reconhece recibos de pagamento, holerites e demonstrativos com texto
selecionável, competência
(`Ref.`, `Referência` ou `Competência` no formato `MM/AA` ou `MM/AAAA`),
coluna de descrição, colunas de Proventos/Provento/Vencimentos e Descontos/Desconto,
e totais por página, inclusive quando o documento também apresenta um total líquido.
O CPF é mostrado no dashboard quando extraído de algum dos documentos processados.
Os dois layouts de recibo Accenture foram validados, incluindo 13º;
outros layouts podem não ser reconhecidos.

As rubricas são separadas em receitas e despesas pela posição nas colunas, e
classificadas como Salário, Bônus, Anuênio, Previdência, INSS, IRRF, Plano de Saúde
(Dental), PLR/PPR, Férias, 13º Salário, Adiantamento, entre outras. Rubricas sem uma
categoria conhecida ficam em `Outros`, preservando a descrição e o código originais.
Quantidades, percentuais, bases de cálculo, FGTS informativo e totais não viram rubricas.

Na planilha XLSX, a aba **Contracheques** apresenta as rubricas e um resumo por
competência, empregador e CNPJ com proventos, descontos e líquido. As despesas não
são somadas como rendimentos. O card de rendimentos e a aba **Totais** consideram
apenas informes; os proventos mensais são mostrados separadamente. A aba
**Contracheques** do dashboard mostra as rubricas e os totais gerais da folha.
Os valores mensais não são lançados na aba **Para IRPF**.

Os totais extraídos são conferidos com as rubricas. Divergências e layouts não
suportados são informados como erros por arquivo, sem impedir a leitura dos demais.
Consulte o terminal da aplicação para o motivo detalhado. Se nenhum arquivo gerar
entradas válidas, a planilha não será gerada. Arquivos duplicados são somados:
revise a seleção para evitar dupla contagem. Os valores mensais podem se sobrepor
a valores de informes anuais; não some os totais das duas fontes entre si.
PDFs digitalizados sem texto precisam passar por OCR antes do envio; OCR automático
ainda não é realizado.

## 4. Executar no modo CLI

O modo CLI processa diretamente o primeiro ZIP encontrado em `input/`.

**Windows:**

```powershell
python -m src.main --cli
```

**macOS/Linux:**

```bash
python3 -m src.main --cli
```

## 5. Encerrar a aplicação

No terminal onde a aplicação está em execução, pressione `Ctrl+C`.

## 6. Consultar os resultados

Os resultados são gravados em `output/`:

- `output/informes_rendimentos.xlsx`
- `output/dashboard.html`

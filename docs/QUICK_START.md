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

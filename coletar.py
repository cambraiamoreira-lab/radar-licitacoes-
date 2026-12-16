import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

# ---------------------------------------------------------------
# Configurações do coletor
# ---------------------------------------------------------------
URL_API = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta"
FUSO = ZoneInfo("America/Sao_Paulo")
DIAS_A_FRENTE = 15
TAMANHO_PAGINA = 50
MAX_PAGINAS = 500
PAUSA_ENTRE_PAGINAS = 1.0
ESPERAS_ENTRE_TENTATIVAS = [5, 15, 30, 60, 120]
MINIMO_ACEITAVEL = 0.9
SITUACAO_ATIVA = "Divulgada no PNCP"
ARQUIVO_SAIDA = Path("dados/editais.json")

CABECALHOS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (compatible; RadarLicitacoes/1.0)",
}


class ErroApi(Exception):
    pass


def pedir_pagina(parametros):
    """Consulta o PNCP. Se ele pedir calma (erro 429), espera e tenta de novo."""
    ultimo_erro = "erro desconhecido"
    for tentativa in range(len(ESPERAS_ENTRE_TENTATIVAS) + 1):
        espera = ESPERAS_ENTRE_TENTATIVAS[min(tentativa, len(ESPERAS_ENTRE_TENTATIVAS) - 1)]
        try:
            resposta = requests.get(
                URL_API, params=parametros, headers=CABECALHOS, timeout=60
            )
            if resposta.status_code == 204:
                return {"data": [], "totalPaginas": 0, "totalRegistros": 0}
            if resposta.status_code == 200:
                return resposta.json()
            ultimo_erro = "código " + str(resposta.status_code)
            if resposta.status_code in (400, 404, 422):
                break
            aviso = resposta.headers.get("Retry-After", "")
            if aviso.isdigit():
                espera = max(espera, min(int(aviso), 180))
        except (requests.RequestException, ValueError) as erro:
            ultimo_erro = str(erro)
        if tentativa < len(ESPERAS_ENTRE_TENTATIVAS):
            print("  aviso:", ultimo_erro, "- esperando", espera, "s", flush=True)
            time.sleep(espera)
    raise ErroApi(ultimo_erro)


def limpar(texto):
    """Tira espaços das pontas; texto vazio vira None."""
    if not isinstance(texto, str):
        return None
    texto = texto.strip()
    return texto or None


def resumir(edital):
    """Guarda só os campos que o app usa, para o arquivo ficar pequeno."""
    unidade = edital.get("unidadeOrgao") or {}
    orgao = edital.get("orgaoEntidade") or {}
    return {
        "objeto": (edital.get("objetoCompra") or "").strip(),
        "orgao": orgao.get("razaoSocial"),
        "cnpj": orgao.get("cnpj"),
        "uf": unidade.get("ufSigla"),
        "cidade": unidade.get("municipioNome"),
        "modalidade": edital.get("modalidadeNome"),
        "valor": edital.get("valorTotalEstimado"),
        "prazo": edital.get("dataEncerramentoProposta"),
        "ano": edital.get("anoCompra"),
        "sequencial": edital.get("sequencialCompra"),
        "link_origem": limpar(edital.get("linkSistemaOrigem")),
        "link_eletronico": limpar(edital.get("linkProcessoEletronico")),
        "publicado_por": limpar(edital.get("usuarioNome")),
    }


def coletar():
    agora = datetime.now(FUSO).replace(tzinfo=None)
    data_final = (agora + timedelta(days=DIAS_A_FRENTE)).strftime("%Y%m%d")
    print("Coletando editais com prazo até", data_final, flush=True)

    brutos = []
    total_informado = 0
    pagina = 1
    total_paginas = 1
    while pagina <= min(total_paginas, MAX_PAGINAS):
        dados = pedir_pagina(
            {"dataFinal": data_final, "pagina": pagina, "tamanhoPagina": TAMANHO_PAGINA}
        )
        if pagina == 1:
            total_paginas = int(dados.get("totalPaginas", 1) or 1)
            total_informado = int(dados.get("totalRegistros", 0) or 0)
            print("PNCP informou", total_informado, "registros em", total_paginas, "páginas", flush=True)
        lote = dados.get("data", [])
        if not lote:
            break
        brutos.extend(lote)
        if pagina % 20 == 0:
            print("  página", pagina, "de", total_paginas, flush=True)
        pagina += 1
        time.sleep(PAUSA_ENTRE_PAGINAS)

    vistos = set()
    editais = []
    for bruto in brutos:
        item = resumir(bruto)
        chave = (item["cnpj"], item["ano"], item["sequencial"])
        if chave in vistos:
            continue
        vistos.add(chave)
        if bruto.get("situacaoCompraNome") != SITUACAO_ATIVA:
            continue
        if not item["prazo"]:
            continue
        editais.append(item)

    lidos = len(vistos)
    if total_informado and lidos < total_informado * MINIMO_ACEITAVEL:
        raise ErroApi(
            "só consegui ler " + str(lidos) + " de " + str(total_informado)
            + " registros; o arquivo anterior foi mantido"
        )

    return {
        "atualizado_em": agora.strftime("%Y-%m-%dT%H:%M:%S"),
        "total_informado": total_informado,
        "lidos": lidos,
        "editais": editais,
    }


def salvar(resultado):
    ARQUIVO_SAIDA.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(resultado, ensure_ascii=False, separators=(",", ":"))
    ARQUIVO_SAIDA.write_text(texto, encoding="utf-8")
    print("Salvo:", len(resultado["editais"]), "editais ativos em", ARQUIVO_SAIDA, flush=True)


if __name__ == "__main__":
    try:
        salvar(coletar())
    except ErroApi as erro:
        print("FALHA:", erro, flush=True)
        sys.exit(1)

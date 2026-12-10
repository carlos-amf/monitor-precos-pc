import os
import json
import re
import time
import random
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests
import requests

WEBHOOK_GERAL = os.environ.get("DISCORD_WEBHOOK", "")
WEBHOOKS_CATEGORIA = {
    "gpu": os.environ.get("WEBHOOK_GPU", ""),
    "cpu": os.environ.get("WEBHOOK_CPU", ""),
    "placa_ram": os.environ.get("WEBHOOK_PLACA_RAM", ""),
    "ssd_fonte": os.environ.get("WEBHOOK_SSD_FONTE", "")
}
ARQUIVO_PRODUTOS = "produtos.json"

def carregar_produtos():
    if not os.path.exists(ARQUIVO_PRODUTOS):
        print(f"⚠️ Erro: Arquivo '{ARQUIVO_PRODUTOS}' não encontrado.")
        return []
    with open(ARQUIVO_PRODUTOS, "r", encoding="utf-8") as f:
        return json.load(f)

def enviar_discord(mensagem, categoria=""):
    url_destino = WEBHOOKS_CATEGORIA.get(categoria) or WEBHOOK_GERAL
    if not url_destino:
        print(f"⚠️ Erro: Nenhum Webhook configurado para '{categoria}' nem no geral.")
        return
    requests.post(url_destino, json={"content": mensagem})

def limpar_valor_brl(texto_preco):
    if not texto_preco:
        return None
    limpo = re.sub(r'[^\d,.]', '', str(texto_preco))
    if ',' in limpo and '.' in limpo:
        limpo = limpo.replace('.', '').replace(',', '.')
    elif ',' in limpo:
        limpo = limpo.replace(',', '.')
    try:
        return float(limpo)
    except ValueError:
        return None

def extrair_kabum(html):
    # Trava anti-falso positivo: ignora se o produto estiver esgotado na KaBuM!
    if "Produto Esgotado" in html or '"available":false' in html.replace(" ", ""):
        return None

    soup = BeautifulSoup(html, "html.parser")
    next_data = soup.find("script", id="__NEXT_DATA__")
    if next_data and next_data.string:
        match_pix = re.search(r'"priceWithDiscount":\s*(\d+(?:\.\d+)?)', next_data.string)
        if match_pix:
            return float(match_pix.group(1))
        match_normal = re.search(r'"price":\s*(\d+(?:\.\d+)?)', next_data.string)
        if match_normal:
            return float(match_normal.group(1))
    return None

def extrair_terabyte(html):
    if "Produto Indisponível" in html or "Avise-me quando chegar" in html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    el_vista = soup.find(id="valVista")
    if el_vista:
        return limpar_valor_brl(el_vista.get_text())
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            dados = json.loads(script.string)
            if isinstance(dados, dict) and dados.get("@type") == "Product":
                ofertas = dados.get("offers", {})
                if "price" in ofertas:
                    return float(ofertas["price"])
        except Exception:
            continue
    return None

def extrair_amazon(html):
    if "Não disponível." in html or "Temporariamente fora de estoque" in html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    preco_box = soup.select_one("#corePriceDisplay_desktop_feature_div span.a-price-whole") or soup.select_one("span.a-price-whole")
    centavos_box = soup.select_one("#corePriceDisplay_desktop_feature_div span.a-price-fraction") or soup.select_one("span.a-price-fraction")
    if preco_box:
        val_int = re.sub(r'\D', '', preco_box.get_text())
        val_cent = re.sub(r'\D', '', centavos_box.get_text()) if centavos_box else "00"
        if val_int:
            return float(f"{val_int}.{val_cent}")
    return None

def extrair_pichau(html):
    if "Produto Indisponível" in html or "Avise-me quando estiver disponível" in html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            dados = json.loads(script.string)
            if isinstance(dados, dict) and dados.get("@type") == "Product":
                ofertas = dados.get("offers", {})
                if isinstance(ofertas, list):
                    ofertas = ofertas[0]
                if "price" in ofertas:
                    return float(ofertas["price"])
        except Exception:
            continue
    return None

def extrair_mercadolivre(html):
    if "Publicação pausada" in html or "Estoque esgotado" in html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    meta_preco = soup.find("meta", itemprop="price")
    if meta_preco and meta_preco.get("content"):
        try:
            return float(meta_preco["content"])
        except ValueError:
            pass
    container = soup.select_one("div.ui-pdp-price__second-line span.andes-money-amount__fraction")
    if container:
        return limpar_valor_brl(container.get_text())
    return None

def obter_preco_loja(url, html):
    url_lower = url.lower()
    if "kabum.com.br" in url_lower:
        return extrair_kabum(html)
    elif "terabyteshop.com.br" in url_lower:
        return extrair_terabyte(html)
    elif "amazon.com.br" in url_lower:
        return extrair_amazon(html)
    elif "pichau.com.br" in url_lower:
        return extrair_pichau(html)
    elif "mercadolivre.com.br" in url_lower:
        return extrair_mercadolivre(html)
    return None

def rodar_monitor():
    produtos = carregar_produtos()
    if not produtos:
        return

    headers_extras = {
        "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    }

    for i, item in enumerate(produtos):
        categoria = item.get("categoria", "")
        print(f"🔎 [{i+1}/{len(produtos)}] ({categoria.upper() or 'GERAL'}) Verificando: {item['nome']}...")
        try:
            resposta = cffi_requests.get(
                item["url"],
                impersonate="chrome124",
                headers=headers_extras,
                timeout=20
            )
            
            if resposta.status_code != 200:
                print(f"❌ Erro ao acessar página (Status {resposta.status_code}) - possível bloqueio.")
                continue

            preco_atual = obter_preco_loja(item["url"], resposta.text)

            if preco_atual is None:
                print("⚠️ Produto esgotado ou preço indisponível no momento.")
                continue

            print(f"💰 Preço atual: R$ {preco_atual:.2f} | Alvo: R$ {item['preco_alvo']:.2f}")

            if preco_atual <= item["preco_alvo"]:
                msg = (
                    f"🚨 **BAIXOU O PREÇO!** 🚨\n"
                    f"**Peça:** {item['nome']}\n"
                    f"**Preço atual:** R$ {preco_atual:.2f} (Alvo: R$ {item['preco_alvo']:.2f})\n"
                    f"**Link:** {item['url']}"
                )
                enviar_discord(msg, categoria)
                print(f"✅ Alerta enviado para o canal '{categoria or 'geral'}'!")
            else:
                print("⏳ Ainda acima do preço desejado.")

        except Exception as erro:
            print(f"❌ Falha na execução: {erro}")

        if i < len(produtos) - 1:
            time.sleep(random.uniform(2, 5))

if __name__ == "__main__":
    rodar_monitor()

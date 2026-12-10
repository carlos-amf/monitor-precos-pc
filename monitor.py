import os
import json
import re
from bs4 import BeautifulSoup
from curl_cffi import requests as cffi_requests
import requests

# Agora a URL fica protegida fora do código!
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK", "")

PRODUTOS = [
    {
        "nome": "Gigabyte RTX 5060 WINDFORCE MAX OC 8GB",
        "url": "https://www.kabum.com.br/produto/1053808/placa-de-video-gigabyte-rtx-5060-windforce-max-oc-v2-8gb-nvidia-geforce-8gb-gddr7-128bit-dlss-ray-tracing-gv-n5060wf2max-ocv2-8gd?gclsrc=aw.ds&&utm_id=22429436057&gad_source=1&gad_campaignid=22429436057&gbraid=0AAAAADx-HyH6HKSvLENN4o17B2-gMcykn&gclid=CjwKCAiAleTYBhA6EiwA9YSDKUmb1SscsnFXQJnkBfLx4H-PJHMODVkFJLPELtouluabH1g9OFEL9hoCtb0QAvD_BwE",
        "preco_alvo": 2850.00
    }
]

def enviar_discord(mensagem):
    if "COLE_SUA_URL" in WEBHOOK_URL:
        print("⚠️ Erro: Você esqueceu de colar a URL do Webhook do Discord!")
        return
    requests.post(WEBHOOK_URL, json={"content": mensagem})

def extrair_preco_kabum(html):
    soup = BeautifulSoup(html, "html.parser")
    
    # Tentativa 1: Lendo o JSON interno do Next.js (__NEXT_DATA__) que contém o preço exato no PIX
    next_data = soup.find("script", id="__NEXT_DATA__")
    if next_data and next_data.string:
        # Procura o campo priceWithDiscount (preço à vista) ou price
        match_pix = re.search(r'"priceWithDiscount":\s*(\d+(?:\.\d+)?)', next_data.string)
        if match_pix:
            return float(match_pix.group(1))
            
        match_normal = re.search(r'"price":\s*(\d+(?:\.\d+)?)', next_data.string)
        if match_normal:
            return float(match_normal.group(1))

    # Tentativa 2: Lendo Schema.org (ld+json)
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            dados = json.loads(script.string)
            if isinstance(dados, dict) and dados.get("@type") == "Product":
                ofertas = dados.get("offers", {})
                if "price" in ofertas:
                    return float(ofertas["price"])
        except Exception:
            continue

    # Tentativa 3: Busca direta no texto HTML visível pelo padrão "R$ 3.899,99"
    texto = soup.get_text()
    precos_encontrados = re.findall(r'R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})', texto)
    if precos_encontrados:
        # Converte "3.899,99" para 3899.99 e pega o menor valor válido (ignora parcelas pequenas)
        valores = []
        for p in precos_encontrados:
            val = float(p.replace(".", "").replace(",", "."))
            if val > 500:  # Filtro simples para ignorar valores de frete ou parcelas
                valores.append(val)
        if valores:
            return min(valores)

    return None

def rodar_monitor():
    for item in PRODUTOS:
        print(f"🔎 Verificando: {item['nome']}...")
        try:
            resposta = cffi_requests.get(item["url"], impersonate="chrome124", timeout=15)
            
            if resposta.status_code != 200:
                print(f"❌ Erro ao acessar página (Status {resposta.status_code})")
                continue

            preco_atual = extrair_preco_kabum(resposta.text)

            if preco_atual is None:
                print("⚠️ Não consegui ler o preço. Salvando 'debug.html' para análise...")
                with open("debug.html", "w", encoding="utf-8") as f:
                    f.write(resposta.text)
                continue

            print(f"💰 Preço atual: R$ {preco_atual:.2f} | Alvo: R$ {item['preco_alvo']:.2f}")

            if preco_atual <= item["preco_alvo"]:
                msg = (
                    f"🚨 **BAIXOU O PREÇO!** 🚨\n"
                    f"**Peça:** {item['nome']}\n"
                    f"**Preço atual:** R$ {preco_atual:.2f} (Seu alvo: R$ {item['preco_alvo']:.2f})\n"
                    f"**Link:** {item['url']}"
                )
                enviar_discord(msg)
                print("✅ Alerta enviado para o Discord!")
            else:
                print("⏳ Ainda acima do preço desejado.")

        except Exception as erro:
            print(f"❌ Falha na execução: {erro}")

if __name__ == "__main__":
    rodar_monitor()

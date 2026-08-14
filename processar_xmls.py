import os
import xml.etree.ElementTree as ET
import psycopg2
from datetime import datetime

# Configurações de Conexão com o PostgreSQL
DB_CONFIG = {
    "dbname": "",
    "user": "",
    "password": "",
    "host": "localhost",
    "port": "5432"
}

DIRETORIO_BASE = "/mnt/bkp_xml"

def parse_data(data_str):
    if not data_str or data_str.strip() == "":
        return None
    for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(data_str.strip(), fmt)
        except ValueError:
            continue
    return None

def parse_float(valor_str):
    if not valor_str or valor_str.strip() == "" or valor_str.strip() == "-":
        return None
    try:
        return float(valor_str.strip().replace('.', '').replace(',', '.'))
    except ValueError:
        return None

def processar_arquivo_xml(caminho_arquivo):
    try:
        tree = ET.parse(caminho_arquivo)
        root = tree.getroot()
     
        dados = {
            "numeroDuv": None,
            "dataHoraSistema": None,
            "portoEstadia": None,
            "dataHoraPrevistaAtracacao": None,
            "dataHoraPrevistaDesatracacao": None,
            "ultimoPortoEscala": None,
            "proximoPortoEscala": None,
            "nomeAgencia": None,
            "cnpjAgenciaNavegacao": None,
            "numeroIMO": None,
            "nomeEmbarcacao": None,
            "tipoEmbarcacao": None,
            "anoFabricacao": None,
            "arqueacaoBruta": None,
            "arqueacaoLiquida": None,
            "dwt": None,
            "comprimento": None,
            "largura": None,
            "caladoMaximo": None,
            "armadores": []
        }

        for elem in root.iter():
            tag = elem.tag
            texto = elem.text.strip() if elem.text else ""
            
            if tag == "numeroDuv" and not dados["numeroDuv"]:
                dados["numeroDuv"] = texto
            elif tag == "dataHoraSistema":
                dados["dataHoraSistema"] = parse_data(texto)
            elif tag == "portoEstadia":
                dados["portoEstadia"] = texto
            elif tag == "dataHoraPrevistaAtracacao":
                dados["dataHoraPrevistaAtracacao"] = parse_data(texto)
            elif tag == "dataHoraPrevistaDesatracacao":
                dados["dataHoraPrevistaDesatracacao"] = parse_data(texto)
            elif tag == "ultimoPortoEscala":
                dados["ultimoPortoEscala"] = texto
            elif tag == "proximoPortoEscala":
                dados["proximoPortoEscala"] = texto
            elif tag == "nomeAgencia":
                dados["nomeAgencia"] = texto
            elif tag == "cnpjAgenciaNavegacao":
                dados["cnpjAgenciaNavegacao"] = texto
            elif tag == "numeroIMO":
                dados["numeroIMO"] = int(texto) if texto.isdigit() else None
            elif tag == "nomeEmbarcacao":
                dados["nomeEmbarcacao"] = texto
            elif tag == "tipoEmbarcacao":
                dados["tipoEmbarcacao"] = texto
            elif tag == "anoFabricacao":
                dados["anoFabricacao"] = int(texto) if texto.isdigit() else None
            elif tag == "arqueacaoBruta":
                dados["arqueacaoBruta"] = parse_float(texto)
            elif tag == "arqueacaoLiquida":
                dados["arqueacaoLiquida"] = parse_float(texto)
            elif tag == "dwt":
                dados["dwt"] = parse_float(texto)
            elif tag == "comprimento":
                dados["comprimento"] = parse_float(texto)
            elif tag == "largura":
                dados["largura"] = parse_float(texto)
            elif tag == "caladoMaximo":
                dados["caladoMaximo"] = parse_float(texto)
            elif tag in ["armadorProprietario", "armadorAfretador"]:
                nome_arm = elem.find("nomeArmador")
                sede_arm = elem.find("sedeArmador")
                if nome_arm is not None and nome_arm.text:
                    dados["armadores"].append({
                        "tipo": tag,
                        "nome": nome_arm.text,
                        "sede": sede_arm.text if sede_arm is not None else None
                    })

        return dados
    except Exception as e:
        return None

def main():
    if not os.path.exists(DIRETORIO_BASE):
        return

    conexao = psycopg2.connect(**DB_CONFIG)
    cursor = conexao.cursor()

    # Carrega DUVs já processados para a memória em formato Set (busca ultra rápida)
    # Isso garante máxima eficiência para ignorar o que já foi lido sem perder tempo
    cursor.execute("SELECT numero_duv FROM processamento_controle;")
    duvs_processados = {row[0] for row in cursor.fetchall()}

    contador_novos = 0

    for raiz, diretorios, arquivos in os.walk(DIRETORIO_BASE):
        for arquivo in arquivos:
            if arquivo.lower().endswith('.xml'):
                caminho_completo = os.path.join(raiz, arquivo)
                
                dados_xml = processar_arquivo_xml(caminho_completo)
                
                if not dados_xml or not dados_xml["numeroDuv"]:
                    continue
                
                duv = dados_xml["numeroDuv"]

                # Eficiência máxima: se o DUV já está na lista de processados, o bot pula instantaneamente
                if duv in duvs_processados:
                    continue

                try:
                    cursor.execute("""
                        INSERT INTO duv_estadia (numero_duv, data_hora_sistema, porto_estadia, data_hora_prevista_atracacao, data_hora_prevista_desatracacao, ultimo_porto_escala, proximo_porto_escala)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (numero_duv) DO NOTHING;
                    """, (
                        duv, dados_xml["dataHoraSistema"], dados_xml["portoEstadia"],
                        dados_xml["dataHoraPrevistaAtracacao"], dados_xml["dataHoraPrevistaDesatracacao"],
                        dados_xml["ultimoPortoEscala"], dados_xml["proximoPortoEscala"]
                    ))

                    if dados_xml["nomeAgencia"]:
                        cursor.execute("""
                            INSERT INTO agente_maritimo (numero_duv, nome_agencia, cnpj_agencia_navegacao)
                            VALUES (%s, %s, %s);
                        """, (duv, dados_xml["nomeAgencia"], dados_xml["cnpjAgenciaNavegacao"]))

                    if dados_xml["nomeEmbarcacao"]:
                        cursor.execute("""
                            INSERT INTO embarcacao (numero_duv, numero_imo, nome_embarcacao, tipo_embarcacao, ano_fabricacao, arqueacao_bruta, arqueacao_liquida, dwt, comprimento, largura, calado_maximo)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """, (
                            duv, dados_xml["numeroIMO"], dados_xml["nomeEmbarcacao"], dados_xml["tipoEmbarcacao"],
                            dados_xml["anoFabricacao"], dados_xml["arqueacaoBruta"], dados_xml["arqueacaoLiquida"],
                            dados_xml["dwt"], dados_xml["comprimento"], dados_xml["largura"], dados_xml["caladoMaximo"]
                        ))

                    for arm in dados_xml["armadores"]:
                        cursor.execute("""
                            INSERT INTO armador (numero_duv, tipo_armador, nome_armador, sede_armador)
                            VALUES (%s, %s, %s, %s);
                        """, (duv, arm["tipo"], arm["nome"], arm["sede"]))

                    # Anota na tabela de controle que este DUV/pasta já foi processado
                    cursor.execute("""
                        INSERT INTO processamento_controle (numero_duv, caminho_pasta)
                        VALUES (%s, %s)
                        ON CONFLICT (numero_duv) DO NOTHING;
                    """, (duv, raiz))

                    conexao.commit()
                    duvs_processados.add(duv)
                    contador_novos += 1

                except Exception as e:
                    conexao.rollback()

    cursor.close()
    conexao.close()
    
    # Exibe apenas um resumo final limpo caso haja novos registros
    if contador_novos > 0:
        print(f"[{datetime.now()}] Sincronização concluída: {contador_novos} novos DUVs importados.")

if __name__ == "__main__":
    main()

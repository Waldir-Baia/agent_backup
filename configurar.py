import configparser
import requests
import os
import logging

# Configuração básica de log para o script de setup
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- INFORMAÇÕES DO SEU SUPABASE (coloque as suas) ---
SUPABASE_URL = "https://supa.moreirait.com.br" # Sua URL do Supabase
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiIsImlzcyI6InN1cGFiYXNlIiwiaWF0IjoxNzU1NTcyNDAwLCJleHAiOjE5MTMzMzg4MDB9.RW34Vw70Tq9dZOqu9CKT1XGH3Qn9PtEuGISghI8qoHc"   # Sua chave 'anon'

def registrar_agendamento_no_supabase(dados_cliente):
    """Envia os dados para criar uma nova linha no Supabase e retorna o registro criado."""
    
    # O nome da sua tabela principal
    url = f"{SUPABASE_URL}/rest/v1/clientes_agendamento_backup"
    
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation" # Pede para o Supabase retornar o objeto criado
    }

    # Monta o objeto JSON para enviar
    # Incluindo um status inicial e agendamento padrão
    payload = {
        'nome_cliente': dados_cliente['nome'],
        'cpf': dados_cliente['cpf'],
        'caminho_origem': dados_cliente['origem'],
        'status': 'pendente',
        'agendamento_cron': '0 23 * * *', # Agendamento padrão: todo dia às 23:00
        'ativo': True
    }

    try:
        logging.info(f"Registrando novo agendamento para o cliente: {dados_cliente['nome']}")
        response = requests.post(url, headers=headers, json=payload)
        response.raise_for_status() # Lança erro para respostas 4xx/5xx
        
        # O Supabase retorna uma lista, pegamos o primeiro (e único) item
        registro_criado = response.json()[0]
        logging.info(f"Agendamento registrado com sucesso! ID: {registro_criado['id']}")
        return registro_criado
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Falha ao registrar agendamento no Supabase: {e.response.text}")
        return None

def criar_arquivo_config(registro_supabase):
    """Cria o arquivo config.ini com o ID retornado pelo Supabase."""
    config = configparser.ConfigParser()
    
    config['SUPABASE'] = {
        'url': SUPABASE_URL,
        'key': SUPABASE_KEY,
        # O ID único retornado pelo Supabase para este agendamento específico
        'id_agendamento': registro_supabase['id'] 
    }
    
    config['AGENTE'] = {
        'diretorio_temporario': 'C:/ProgramData/AgenteBackup/temp',
        'intervalo_check': 300 # 5 minutos
    }

    try:
        with open('config.ini', 'w') as configfile:
            config.write(configfile)
        logging.info("Arquivo config.ini criado com sucesso!")
        return True
    except IOError as e:
        logging.error(f"Não foi possível escrever o arquivo config.ini: {e}")
        return False

def main():
    print("--- Assistente de Configuração do Agente de Backup ---")
    
    dados = {}
    dados['nome'] = input("Digite o nome completo do cliente: ")
    dados['cpf'] = input("Digite o CPF ou CNPJ do cliente: ")
    
    while True:
        dados['origem'] = input(r"Digite o caminho COMPLETO da pasta para backup (ex: C:\Usuarios\Fulano\Documentos): ")
        if os.path.exists(dados['origem']):
            break
        else:
            print(f"ATENÇÃO: O caminho '{dados['origem']}' não foi encontrado. Por favor, verifique e digite novamente.")

    # --- Lógica principal ---
    registro = registrar_agendamento_no_supabase(dados)
    
    if registro:
        if criar_arquivo_config(registro):
            print("\nConfiguração concluída com sucesso!")
            print("O próximo passo é instalar e iniciar o serviço do agente.")
        else:
            print("\nERRO: A configuração falhou ao tentar criar o arquivo .ini.")
    else:
        print("\nERRO: A configuração falhou ao tentar registrar os dados no servidor.")

    input("\nPressione Enter para sair.")


if __name__ == '__main__':
    main()

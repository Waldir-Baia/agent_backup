# Importações para o Serviço do Windows
import servicemanager
import socket
import sys
import win32event
import win32service
import win32serviceutil

# Nossas importações originais
import configparser
import requests
import os
import shutil
import time
import logging
from datetime import datetime
from cryptography.fernet import Fernet


LOG_FILE = os.path.join(os.getenv('PROGRAMDATA'), 'AgenteBackup', 'agente.log')
os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[logging.FileHandler(LOG_FILE), logging.StreamHandler()])

def gerar_chave_criptografia():
    """Gera uma nova chave (deve ser feito uma vez e armazenado com segurança)."""
    return Fernet.generate_key()

def criptografar_arquivo(caminho_arquivo, chave):
    """Criptografa um arquivo e o substitui pela versão criptografada."""
    f = Fernet(chave)
    try:
        with open(caminho_arquivo, 'rb') as file:
            dados_originais = file.read()
        
        dados_criptografados = f.encrypt(dados_originais)
        
        with open(caminho_arquivo, 'wb') as file:
            file.write(dados_criptografados)
            
        logging.info(f"Arquivo {caminho_arquivo} criptografado com sucesso.")
        return True
    except Exception as e:
        logging.error(f"Erro ao criptografar o arquivo {caminho_arquivo}: {e}")
        return False
    
    # --- Funções Principais do Agente ---
def carregar_configuracao():
    """Lê o arquivo config.ini e retorna um objeto de configuração."""
    config = configparser.ConfigParser()
    config.read('config.ini')
    return config

def obter_tarefa_do_supabase(config):
    """
    Contata a API do Supabase para verificar se a tarefa específica deste agente
    está no estado 'pendente' para ser executada.
    """
    try:
        # --- 1. Leitura das Configurações do arquivo .ini ---
        # Agora, todas as informações vêm do config.ini, tornando o agente mais seguro e flexível.
        supabase_url = config['SUPABASE']['url']
        supabase_key = config['SUPABASE']['key']
        id_agendamento = config['SUPABASE']['id_agendamento'] # O ID único deste agendamento
        
    except KeyError as e:
        logging.error(f"Erro: A chave {e} não foi encontrada no arquivo config.ini. Execute o script de configuração novamente.")
        return None

    # --- 2. Montagem da Requisição ---
    # Usamos o nome correto da sua tabela: 'clientes_agendamento_backup'
    url = f"{supabase_url}/rest/v1/clientes_agendamento_backup"
    
    headers = {
        "apikey": supabase_key,
        "Authorization": f"Bearer {supabase_key}"
    }
    
    # --- 3. Lógica de Busca Mais Precisa (A Mudança Mais Importante) ---
    # Em vez de procurar por um cliente, o agente agora pergunta sobre si mesmo.
    # "A minha tarefa específica (com este ID) está com o status 'pendente'?"
    params = {
        "select": "*",
        "id": f"eq.{id_agendamento}",  # Filtra pelo ID único do agendamento
        "status": "eq.pendente",      # E verifica se o status está 'pendente'
        "limit": 1                    # Garante que só recebemos um resultado
    }

    try:
        logging.info(f"Verificando tarefa ID {id_agendamento} no Supabase...")
        response = requests.get(url, headers=headers, params=params)
        
        # Lança um erro para respostas como 4xx (erro do cliente) ou 5xx (erro do servidor)
        response.raise_for_status()
        
        tarefas = response.json()
        
        # Se a lista de tarefas não estiver vazia, significa que nossa tarefa foi encontrada e está pendente
        if tarefas:
            tarefa = tarefas[0]
            logging.info(f"Tarefa recebida do Supabase: ID {tarefa['id']} com status '{tarefa['status']}'")
            return tarefa
        
        # Se a lista estiver vazia, a tarefa não está 'pendente' (pode já ter sido concluída ou estar em andamento)
        logging.info("Nenhuma tarefa pendente encontrada para este agendamento.")
        return None
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Não foi possível contatar o Supabase: {e}")
        # Se a resposta tiver conteúdo (como um erro detalhado do Supabase), mostre no log
        if e.response is not None:
            logging.error(f"Detalhes do erro: {e.response.text}")
        return None
    except Exception as e:
        logging.error(f"Ocorreu um erro inesperado: {e}")
        return None

def executar_backup(tarefa, config):
    """Executa a compactação do diretório especificado na tarefa."""
    caminho_origem = tarefa['caminho_a_copiar']
    dir_temp = config['agente']['diretorio_temporario']
    
    if not os.path.exists(caminho_origem):
        logging.error(f"O caminho de origem '{caminho_origem}' não existe.")
        return None

    # Cria o diretório temporário se não existir
    os.makedirs(dir_temp, exist_ok=True)
    
    # Gera um nome de arquivo único
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    nome_arquivo = f"backup_{tarefa['id']}_{timestamp}"
    caminho_arquivo_zip = os.path.join(dir_temp, nome_arquivo)
    
    try:
        logging.info(f"Iniciando compactação de '{caminho_origem}' para '{caminho_arquivo_zip}.zip'")
        shutil.make_archive(caminho_arquivo_zip, 'zip', caminho_origem)
        logging.info("Compactação concluída.")
        return f"{caminho_arquivo_zip}.zip"
    except Exception as e:
        logging.error(f"Falha ao compactar o diretório: {e}")
        return None

def enviar_arquivo_e_reportar(caminho_arquivo, tarefa, config, sucesso, erro_msg=""):
    """Envia o arquivo de backup (se houver) e o status final para o servidor."""
    url = f"{config['servidor']['url_api']}/jobs/status/{tarefa['id']}"
    headers = {'Authorization': f"Bearer {config['servidor']['chave_api']}"}
    
    dados_status = {
        'status': 'sucesso' if sucesso else 'falha',
        'mensagem': erro_msg
    }
    
    files = {}
    if sucesso and caminho_arquivo:
        try:
            files = {'arquivo_backup': (os.path.basename(caminho_arquivo), open(caminho_arquivo, 'rb'))}
            logging.info(f"Enviando arquivo {caminho_arquivo} para o servidor...")
        except IOError as e:
            logging.error(f"Não foi possível ler o arquivo de backup: {e}")
            dados_status['status'] = 'falha'
            dados_status['mensagem'] = str(e)
            sucesso = False
    
    try:
        response = requests.post(url, headers=headers, data=dados_status, files=files)
        response.raise_for_status()
        logging.info("Status e arquivo (se houver) enviados com sucesso.")
    except requests.exceptions.RequestException as e:
        logging.error(f"Falha ao reportar status para o servidor: {e}")
    finally:
        # Fecha o arquivo se ele foi aberto
        if 'arquivo_backup' in files:
            files['arquivo_backup'][1].close()
        # Limpa o arquivo temporário
        if caminho_arquivo and os.path.exists(caminho_arquivo):
            os.remove(caminho_arquivo)
            logging.info(f"Arquivo temporário {caminho_arquivo} removido.")

class AgenteBackupService(win32serviceutil.ServiceFramework):
    _svc_name_ = "AgenteBackupCustom"
    _svc_display_name_ = "Agente de Backup Customizado"
    _svc_description_ = "Este serviço executa tarefas de backup para o sistema de controle central."

    def __init__(self, args):
        win32serviceutil.ServiceFramework.__init__(self, args)
        self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
        socket.setdefaulttimeout(60)
        self.is_running = True

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self.hWaitStop)
        self.is_running = False

    def SvcDoRun(self):
        servicemanager.LogMsg(servicemanager.EVENTLOG_INFORMATION_TYPE,
                              servicemanager.PYS_SERVICE_STARTED,
                              (self._svc_name_, ''))
        self.main_loop()

    def main_loop(self):
        """Esta é a nossa lógica principal, adaptada para o serviço."""
        # O caminho do config.ini precisa ser absoluto, pois o serviço
        # pode rodar de um diretório diferente (ex: C:\Windows\System32)
        script_dir = os.path.dirname(os.path.realpath(sys.executable if getattr(sys, 'frozen', False) else __file__))
        config_path = os.path.join(script_dir, 'config.ini')
        
        try:
            config = configparser.ConfigParser()
            config.read(config_path)
            intervalo = int(config['agente']['intervalo_check'])
            CHAVE_EXEMPLO = b'pLd8z3hG8hY9bU5B-gP_Ld7qK3rE2sW1fC0jV4uX6zM=' # Lembre-se de gerenciar essa chave de forma segura!
        except Exception as e:
            logging.error(f"Erro ao carregar configuração: {e}")
            # Se a config falhar, não há como continuar.
            return

        while self.is_running:
            try:
                # COLE AQUI A LÓGICA DE DENTRO DO `while True` DO SCRIPT LINUX
                tarefa = obter_tarefa_do_supabase(config) # Supondo que você colou a função
                
                if tarefa:
                    caminho_do_backup = executar_backup(tarefa, config)
                    
                    if caminho_do_backup:
                        if criptografar_arquivo(caminho_do_backup, CHAVE_EXEMPLO):
                            enviar_arquivo_e_reportar(caminho_do_backup, tarefa, config, sucesso=True)
                        else:
                            msg_erro = "Falha na criptografia do backup."
                            logging.error(msg_erro)
                            enviar_arquivo_e_reportar(None, tarefa, config, sucesso=False, erro_msg=msg_erro)
                    else:
                        msg_erro = "Falha ao criar o arquivo de backup local."
                        logging.error(msg_erro)
                        enviar_arquivo_e_reportar(None, tarefa, config, sucesso=False, erro_msg=msg_erro)
                
                # Aguarda o intervalo ou um sinal de parada
                time.sleep(intervalo)
            
            except Exception as e:
                logging.error(f"Ocorreu um erro inesperado no loop principal: {e}")
                time.sleep(intervalo) # Evita loop de erro muito rápido

if __name__ == '__main__':
    if len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(AgenteBackupService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(AgenteBackupService)
    
    

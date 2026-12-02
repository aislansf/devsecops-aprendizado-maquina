"""Download e tradução para pt-BR do AIT Alert Data Set (AIT-ADS).

Baixa os alertas rotulados (CSV) e as janelas das fases do ataque, traduz colunas,
rótulos e descrições para o português, acrescenta a severidade de cada tipo de alerta
e grava em data/raw/:

- alertas.csv: 2.655.821 alertas dos 8 cenários, um por linha;
- fases.csv: início e fim de cada fase do ataque, por cenário.

Fontes (dados sob licença CC BY 4.0):
- Repositório: https://github.com/ait-aecid/alert-data-set
- Zenodo (DOI 10.5281/zenodo.8263181): https://zenodo.org/records/8263181

A severidade não está nos CSVs, só na versão JSON da base (ait_ads.zip, ~2,8 GB
descompactado). Ela é fixa por tipo de alerta em todos os cenários, então foi extraída
uma única vez para as tabelas NIVEL_WAZUH e SEVERIDADE_SURICATA abaixo e o JSON não é
baixado. Os alertas do AMiner não têm severidade.

Uso:
    uv run python -m src.data.download            # baixa só se os arquivos não existirem
    uv run python -m src.data.download --force    # baixa e gera de novo
"""

from __future__ import annotations

import argparse
import io
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

RAW_DIR = Path(__file__).resolve().parents[2] / "data" / "raw"

URL_ALERTAS = (
    "https://raw.githubusercontent.com/ait-aecid/alert-data-set/main/alerts_csv/alerts_csv.zip"
)
URL_FASES = "https://zenodo.org/records/8263181/files/labels.csv?download=1"

# Prefixo da descrição original -> IDS de origem.
PREFIXOS_IDS = {
    "Wazuh: ": "Wazuh",
    "Suricata: Alert - ": "Suricata",
    "AMiner: ": "AMiner",
}

# Fases do ataque (time_label do CSV e attack do labels.csv).
FASES = {
    "false_positive": "falso_positivo",
    "network_scans": "varredura_rede",
    "service_scans": "varredura_servicos",
    "dirb": "enumeracao_diretorios_web",
    "wpscan": "varredura_wordpress",
    "cracking": "quebra_senha",
    "webshell": "webshell",
    "reverse_shell": "shell_reverso",
    "privilege_escalation": "escalada_privilegio",
    "service_stop": "parada_servico",
    "dnsteal": "exfiltracao_dns",
}

# Eventos do ataque (event_label do CSV); "-" indica alerta sem rótulo de evento.
EVENTOS = {
    "-": "sem_rotulo",
    "dirb": "enumeracao_diretorios_web",
    "wpscan": "varredura_wordpress",
    "dnsteal": "exfiltracao_dns",
    "service_scan": "varredura_servico",
    "dns_scan": "varredura_dns",
    "crack_passwords": "quebra_senhas",
    "online_cracking": "quebra_senha_online",
    "webshell_cmd": "comando_webshell",
    "attacker_change_user": "troca_usuario_atacante",
    "escalated_sudo_command": "comando_sudo_escalado",
}

_AUDIT = "nos logs de auditoria"

# Descrição original (sem o prefixo do IDS) -> descrição em pt-BR.
DESCRICOES = {
    # AMiner
    "New characters in Apache Access referer.": (
        "Novos caracteres no referer do log de acesso do Apache"
    ),
    "New characters in Apache Access request.": (
        "Novos caracteres na requisição do log de acesso do Apache"
    ),
    "Unusual occurrence frequencies of Apache Access request methods.": (
        "Frequência incomum de métodos de requisição no log de acesso do Apache"
    ),
    "High entropy in Apache Access referer.": "Alta entropia no referer do log de acesso do Apache",
    "High entropy in Apache Access request.": (
        "Alta entropia na requisição do log de acesso do Apache"
    ),
    "High entropy in Apache Access user agent.": (
        "Alta entropia no user agent do log de acesso do Apache"
    ),
    "Unusual occurrence frequencies of Apache Access logs.": (
        "Frequência incomum de eventos no log de acesso do Apache"
    ),
    "New request method in Apache Access log.": (
        "Novo método de requisição no log de acesso do Apache"
    ),
    "New status code in Apache Access log.": "Novo código de status no log de acesso do Apache",
    "New event type.": "Novo tipo de evento",
    **{
        f"New {p} parameter combination in Audit logs.": (
            f"Nova combinação de parâmetros {p} {_AUDIT}"
        )
        for p in (
            "apparmor",
            "cred_acq",
            "cred_disp",
            "cred_refr",
            "login",
            "service_start",
            "service_stop",
            "syscall",
            "user_acct",
            "user_auth",
            "user_cmd",
            "user_end",
            "user_login",
            "user_start",
        )
    },
    "New characters in DNS domain.": "Novos caracteres no domínio DNS",
    "Unusual occurrence frequencies of DNS log events.": (
        "Frequência incomum de eventos no log de DNS"
    ),
    "Unusual occurrence frequencies of DNS query IPs.": (
        "Frequência incomum de IPs nas consultas DNS"
    ),
    "Unusual occurrence frequencies of DNS query records.": (
        "Frequência incomum de registros nas consultas DNS"
    ),
    "High entropy in DNS domain.": "Alta entropia no domínio DNS",
    "Unusual occurrence frequencies of query records in DNS logs.": (
        "Frequência incomum de registros de consulta nos logs de DNS"
    ),
    "New ip address in DNS logs.": "Novo endereço IP nos logs de DNS",
    "New query record in DNS logs.": "Novo registro de consulta nos logs de DNS",
    "CPU value deviates from average in monitoring logs.": (
        "Uso de CPU desvia da média nos logs de monitoramento"
    ),
    "CPU value out of expected range in monitoring logs.": (
        "Uso de CPU fora da faixa esperada nos logs de monitoramento"
    ),
    # Suricata
    "ET INFO Suspicious Domain (*.ga) in TLS SNI": "Domínio suspeito (*.ga) no SNI do TLS",
    "ET DNS DNS Lookup for localhost.DOMAIN.TLD": "Consulta DNS para localhost.DOMINIO.TLD",
    "ET DNS Query for .cc TLD": "Consulta DNS para o TLD .cc",
    "ET DNS Query for .su TLD (Soviet Union) Often Malware Related": (
        "Consulta DNS para o TLD .su (União Soviética), frequentemente ligado a malware"
    ),
    "ET DNS Query for .to TLD": "Consulta DNS para o TLD .to",
    "ET DNS Query to a *.pw domain - Likely Hostile": (
        "Consulta DNS para domínio *.pw, provavelmente hostil"
    ),
    "ET INFO DNS Query for Suspicious .ga Domain": "Consulta DNS para domínio .ga suspeito",
    "ET INFO Observed DNS Query to .biz TLD": "Consulta DNS observada para o TLD .biz",
    "ET INFO Observed DNS Query to .cloud TLD": "Consulta DNS observada para o TLD .cloud",
    "SURICATA DNS Unsolicited response": "DNS: resposta não solicitada",
    "ET SCAN Behavioral Unusual Port 445 traffic Potential Scan or Infection": (
        "Tráfego incomum na porta 445: possível varredura ou infecção"
    ),
    "ET POLICY GNU/Linux APT User-Agent Outbound likely related to package management": (
        "User-Agent do APT (GNU/Linux) em tráfego de saída, provavelmente gerenciamento de pacotes"
    ),
    "ET HUNTING Possible COVID-19 Domain in SSL Certificate M2": (
        "Possível domínio de COVID-19 em certificado SSL (M2)"
    ),
    "ET HUNTING Suspicious Domain Request for Possible COVID-19 Domain M1": (
        "Requisição suspeita a possível domínio de COVID-19 (M1)"
    ),
    "ET HUNTING Suspicious TLS SNI Request for Possible COVID-19 Domain M1": (
        "Requisição TLS SNI suspeita a possível domínio de COVID-19 (M1)"
    ),
    "ET SCAN Possible Nmap User-Agent Observed": "Possível User-Agent do Nmap observado",
    "SURICATA HTTP gzip decompression failed": "HTTP: falha na descompressão gzip",
    "SURICATA HTTP unable to match response to request": (
        "HTTP: resposta sem requisição correspondente"
    ),
    "SURICATA HTTP invalid response chunk len": "HTTP: tamanho de chunk inválido na resposta",
    "ET INFO Session Traversal Utilities for NAT (STUN Binding Request)": (
        "STUN (travessia de NAT): requisição de binding"
    ),
    "ET INFO Session Traversal Utilities for NAT (STUN Binding Response)": (
        "STUN (travessia de NAT): resposta de binding"
    ),
    "SURICATA SMTP invalid reply": "SMTP: resposta inválida",
    "SURICATA SMTP no server welcome message": "SMTP: servidor sem mensagem de boas-vindas",
    "SURICATA TLS certificate invalid der": "TLS: certificado DER inválido",
    "ET INFO TLS Handshake Failure": "TLS: falha no handshake",
    "SURICATA TLS invalid handshake message": "TLS: mensagem de handshake inválida",
    "SURICATA TLS invalid record/traffic": "TLS: registro ou tráfego inválido",
    "SURICATA TLS invalid SSLv2 header": "TLS: cabeçalho SSLv2 inválido",
    "SURICATA TLS invalid record type": "TLS: tipo de registro inválido",
    # Wazuh
    "Web server 400 error code.": "Servidor web: código de erro 400",
    "Web server 500 error code (Internal Error).": (
        "Servidor web: código de erro 500 (erro interno)"
    ),
    "Common web attack.": "Ataque web comum",
    "CMS (WordPress or Joomla) brute force attempt.": (
        "CMS (WordPress ou Joomla): tentativa de força bruta"
    ),
    "CMS (WordPress or Joomla) login attempt.": "CMS (WordPress ou Joomla): tentativa de login",
    "Suspicious URL access.": "Acesso a URL suspeita",
    "IDS event.": "Evento de IDS",
    "First time this IDS alert is generated.": "Alerta de IDS gerado pela primeira vez",
    "Multiple IDS alerts for same id (ignoring now this id).": (
        "Múltiplos alertas de IDS com o mesmo id (o id passa a ser ignorado)"
    ),
    "Multiple IDS alerts for same id.": "Múltiplos alertas de IDS com o mesmo id",
    "Multiple IDS events from same source ip (ignoring now this srcip and id).": (
        "Múltiplos eventos de IDS do mesmo IP de origem (IP e id passam a ser ignorados)"
    ),
    "Multiple IDS events from same source ip.": "Múltiplos eventos de IDS do mesmo IP de origem",
    "Multiple web server 400 error codes from same source ip.": (
        "Múltiplos erros 400 do servidor web vindos do mesmo IP de origem"
    ),
    "Auditd: SELinux permission check.": "Auditd: verificação de permissão do SELinux",
    "PAM: Login session closed.": "PAM: sessão de login encerrada",
    "PAM: Login session opened.": "PAM: sessão de login aberta",
    "PAM: User login failed.": "PAM: falha no login do usuário",
    "PAM: Multiple failed logins in a small period of time.": (
        "PAM: várias falhas de login em pouco tempo"
    ),
    "sshd: authentication success.": "sshd: autenticação bem-sucedida",
    "sshd: insecure connection attempt (scan).": (
        "sshd: tentativa de conexão insegura (varredura)"
    ),
    "First time user executed sudo.": "Usuário executou sudo pela primeira vez",
    "Successful sudo to ROOT executed.": "sudo para ROOT executado com sucesso",
    "User successfully changed UID.": "Usuário trocou de UID com sucesso",
    "Apache: Attempt to access forbidden directory index.": (
        "Apache: tentativa de acessar índice de diretório proibido"
    ),
    "Apache: Attempt to access forbidden file or directory.": (
        "Apache: tentativa de acessar arquivo ou diretório proibido"
    ),
    "Dovecot brute force attack (multiple auth failures).": (
        "Dovecot: ataque de força bruta (várias falhas de autenticação)"
    ),
    "Dovecot Invalid User Login Attempt.": "Dovecot: tentativa de login com usuário inválido",
    "ClamAV database update": "ClamAV: atualização da base de dados",
    "Dovecot Authentication Success.": "Dovecot: autenticação bem-sucedida",
    "syslog: User authentication failure.": "syslog: falha de autenticação do usuário",
}

# rule.level do Wazuh (0 a 15, maior = mais grave) por descrição original. Vale para os
# alertas do Wazuh e do Suricata, que chegam ao SOC pelo Wazuh (sempre com nível 3).
# Extraído do ait_ads.zip (Zenodo), conferido nos 8 cenários: o valor não varia.
NIVEL_WAZUH = {
    "Apache: Attempt to access forbidden directory index.": 5,
    "Apache: Attempt to access forbidden file or directory.": 5,
    "Auditd: SELinux permission check.": 3,
    "CMS (WordPress or Joomla) brute force attempt.": 8,
    "CMS (WordPress or Joomla) login attempt.": 3,
    "ClamAV database update": 3,
    "Common web attack.": 6,
    "Dovecot Authentication Success.": 3,
    "Dovecot Invalid User Login Attempt.": 5,
    "Dovecot brute force attack (multiple auth failures).": 10,
    "First time this IDS alert is generated.": 8,
    "First time user executed sudo.": 4,
    "IDS event.": 6,
    "Multiple IDS alerts for same id (ignoring now this id).": 11,
    "Multiple IDS alerts for same id.": 10,
    "Multiple IDS events from same source ip (ignoring now this srcip and id).": 11,
    "Multiple IDS events from same source ip.": 10,
    "Multiple web server 400 error codes from same source ip.": 10,
    "PAM: Login session closed.": 3,
    "PAM: Login session opened.": 3,
    "PAM: Multiple failed logins in a small period of time.": 10,
    "PAM: User login failed.": 5,
    "Successful sudo to ROOT executed.": 3,
    "Suspicious URL access.": 6,
    "User successfully changed UID.": 3,
    "Web server 400 error code.": 5,
    "Web server 500 error code (Internal Error).": 5,
    "sshd: authentication success.": 3,
    "sshd: insecure connection attempt (scan).": 6,
    "syslog: User authentication failure.": 5,
}

# alert.severity do Suricata (1 = mais grave, 3 = menos grave) por descrição original.
SEVERIDADE_SURICATA = {
    "ET DNS DNS Lookup for localhost.DOMAIN.TLD": 2,
    "ET DNS Query for .cc TLD": 2,
    "ET DNS Query for .su TLD (Soviet Union) Often Malware Related": 2,
    "ET DNS Query for .to TLD": 2,
    "ET DNS Query to a *.pw domain - Likely Hostile": 2,
    "ET HUNTING Possible COVID-19 Domain in SSL Certificate M2": 2,
    "ET HUNTING Suspicious Domain Request for Possible COVID-19 Domain M1": 2,
    "ET HUNTING Suspicious TLS SNI Request for Possible COVID-19 Domain M1": 2,
    "ET INFO DNS Query for Suspicious .ga Domain": 2,
    "ET INFO Observed DNS Query to .biz TLD": 2,
    "ET INFO Observed DNS Query to .cloud TLD": 2,
    "ET INFO Session Traversal Utilities for NAT (STUN Binding Request)": 1,
    "ET INFO Session Traversal Utilities for NAT (STUN Binding Response)": 1,
    "ET INFO Suspicious Domain (*.ga) in TLS SNI": 2,
    "ET INFO TLS Handshake Failure": 2,
    "ET POLICY GNU/Linux APT User-Agent Outbound likely related to package management": 3,
    "ET SCAN Behavioral Unusual Port 445 traffic Potential Scan or Infection": 3,
    "ET SCAN Possible Nmap User-Agent Observed": 1,
    "SURICATA DNS Unsolicited response": 3,
    "SURICATA HTTP gzip decompression failed": 3,
    "SURICATA HTTP invalid response chunk len": 3,
    "SURICATA HTTP unable to match response to request": 3,
    "SURICATA SMTP invalid reply": 3,
    "SURICATA SMTP no server welcome message": 3,
    "SURICATA TLS certificate invalid der": 3,
    "SURICATA TLS invalid SSLv2 header": 3,
    "SURICATA TLS invalid handshake message": 3,
    "SURICATA TLS invalid record type": 3,
    "SURICATA TLS invalid record/traffic": 3,
}
NIVEL_WAZUH.update(dict.fromkeys(SEVERIDADE_SURICATA, 3))

COLUNAS_ALERTAS = [
    "cenario",
    "tempo",
    "ids",
    "codigo",
    "descricao",
    "host",
    "ip",
    "nivel_wazuh",
    "severidade_suricata",
    "fase",
    "evento",
]


def baixar(url: str) -> bytes:
    """Baixa `url` e devolve o conteúdo em memória."""
    print(f"[..] baixando {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
    with urllib.request.urlopen(req) as resp:
        return resp.read()


def _traduzir(serie: pd.Series, mapa: dict[str, str], nome: str) -> pd.Series:
    """Aplica `mapa` à série e falha se algum valor não tiver tradução."""
    faltando = sorted(set(serie.unique()) - set(mapa))
    if faltando:
        raise ValueError(f"Valores de {nome} sem tradução: {faltando}")
    return serie.map(mapa)


def _separar_ids(nomes: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Separa o IDS de origem do restante da descrição original."""
    ids = pd.Series(pd.NA, index=nomes.index, dtype="string")
    base = nomes.astype("string")
    for prefixo, nome_ids in PREFIXOS_IDS.items():
        tem = nomes.str.startswith(prefixo)
        ids[tem] = nome_ids
        base[tem] = nomes[tem].str.removeprefix(prefixo)
    if ids.isna().any():
        raise ValueError(f"Descrições sem IDS conhecido: {sorted(nomes[ids.isna()].unique())}")
    return ids, base


def traduzir_alertas(df: pd.DataFrame, cenario: str) -> pd.DataFrame:
    """Traduz um CSV de alertas do AIT-ADS e acrescenta IDS e severidade."""
    ids, base = _separar_ids(df["name"])
    return pd.DataFrame(
        {
            "cenario": cenario,
            "tempo": df["time"],
            "ids": ids,
            "codigo": df["short"],
            "descricao": _traduzir(base, DESCRICOES, "name"),
            "host": df["host"],
            "ip": df["ip"],
            "nivel_wazuh": base.map(NIVEL_WAZUH).astype("Int64"),
            "severidade_suricata": base.map(SEVERIDADE_SURICATA).astype("Int64"),
            "fase": _traduzir(df["time_label"], FASES, "time_label"),
            "evento": _traduzir(df["event_label"], EVENTOS, "event_label"),
        },
        columns=COLUNAS_ALERTAS,
    )


def traduzir_fases(df: pd.DataFrame) -> pd.DataFrame:
    """Traduz o labels.csv (janelas das fases do ataque)."""
    return pd.DataFrame(
        {
            "cenario": df["scenario"],
            "fase": _traduzir(df["attack"], FASES, "attack"),
            "inicio": df["start"].astype("int64"),
            "fim": df["end"].astype("int64"),
        }
    )


def ler_alertas(conteudo_zip: bytes) -> pd.DataFrame:
    """Lê e traduz os CSVs de alertas de todos os cenários contidos no zip."""
    partes = []
    with zipfile.ZipFile(io.BytesIO(conteudo_zip)) as zf:
        for membro in sorted(zf.namelist()):
            nome = Path(membro).name
            if not nome.endswith("_alerts.txt"):
                continue
            cenario = nome.removesuffix("_alerts.txt")
            with zf.open(membro) as f:
                partes.append(traduzir_alertas(pd.read_csv(f, dtype=str), cenario))
            print(f"[ok] {cenario}: {len(partes[-1]):,} alertas")
    alertas = pd.concat(partes, ignore_index=True)
    alertas["tempo"] = alertas["tempo"].astype("int64")
    return alertas.sort_values(["cenario", "tempo"], kind="stable", ignore_index=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="baixa e gera de novo")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    destino_alertas = RAW_DIR / "alertas.csv"
    destino_fases = RAW_DIR / "fases.csv"

    if args.force or not destino_fases.exists():
        fases = traduzir_fases(pd.read_csv(io.BytesIO(baixar(URL_FASES))))
        fases.to_csv(destino_fases, index=False)
        print(f"[ok] {destino_fases.name}: {len(fases)} linhas")
    else:
        print(f"[ok] {destino_fases.name} já existe, pulando")

    if args.force or not destino_alertas.exists():
        alertas = ler_alertas(baixar(URL_ALERTAS))
        alertas.to_csv(destino_alertas, index=False)
        print(f"[ok] {destino_alertas.name}: {len(alertas):,} alertas")
    else:
        print(f"[ok] {destino_alertas.name} já existe, pulando")


if __name__ == "__main__":
    main()

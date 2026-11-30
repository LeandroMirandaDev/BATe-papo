"""Clientes das APIs externas. Regra de privacidade: nenhuma função aqui recebe o relato ou dados do paciente."""


class ExternaIndisponivel(Exception):
    """A API externa não respondeu (sem internet, chave ausente, cota estourada). Os agentes seguem sem ela."""

import html
import logging
import mimetypes
import os

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)

MAX_EMAIL_ATTACHMENT_BYTES = 8 * 1024 * 1024


def get_frontend_base_url() -> str:
	configured = (getattr(settings, "FRONTEND_URL", "") or "").strip().rstrip("/")
	if configured:
		return configured

	origins = getattr(settings, "CSRF_TRUSTED_ORIGINS", []) or []
	for origin in origins:
		clean = str(origin).strip().rstrip("/")
		if clean.startswith(("https://", "http://")) and "localhost" not in clean and "127.0.0.1" not in clean:
			return clean
	return "http://localhost:3000"


def _render_institutional_email(*, title: str, intro_html: str, body_html: str, footer_note: str) -> str:
	return f"""\
<!DOCTYPE html>
<html lang="pt-BR">
  <body style="margin: 0; padding: 24px; background-color: #f4f7f4; font-family: Arial, Helvetica, sans-serif; color: #222; line-height: 1.55;">
    <div style="max-width: 640px; margin: 0 auto; background-color: #ffffff; border: 1px solid #d9e8d8; border-radius: 14px; overflow: hidden;">
      <div style="background: linear-gradient(135deg, #006428 0%, #1D5C1B 60%, #359830 100%); padding: 24px 28px; color: #ffffff;">
        <p style="margin: 0 0 6px 0; font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #d1fae5; font-weight: bold;">
          Observatório Regional do Turismo • IFSULDEMINAS
        </p>
        <h2 style="margin: 0; font-size: 22px; line-height: 1.3; color: #ffffff;">{html.escape(title)}</h2>
      </div>
      <div style="padding: 24px 28px;">
        <div style="margin-bottom: 18px; font-size: 14px; color: #292929;">{intro_html}</div>
        {body_html}
        <hr style="border: 0; border-top: 1px solid #e5efe4; margin: 24px 0 16px 0;" />
        <p style="margin: 0; font-size: 12px; color: #5c6b5c;">{footer_note}</p>
      </div>
    </div>
  </body>
</html>
"""


def _table_row(label: str, value: str, *, mono: bool = False) -> str:
	safe_label = html.escape(label)
	safe_value = html.escape(value)
	val_style = "font-family: Consolas, Monaco, monospace; font-weight: bold; color: #006428;" if mono else "color: #222;"
	return (
		f'<tr><td style="padding: 8px 12px; border-bottom: 1px solid #eaf4e9; font-weight: bold; '
		f'color: #1D5C1B; width: 38%; vertical-align: top;">{safe_label}</td>'
		f'<td style="padding: 8px 12px; border-bottom: 1px solid #eaf4e9; {val_style}">{safe_value}</td></tr>'
	)


def send_new_request_notification_email(solicitacao) -> str:
	"""Envia e-mail HTML + texto para a coordenação ao receber nova solicitação no Fale Conosco."""
	recipient = getattr(settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com")
	from_email = settings.DEFAULT_FROM_EMAIL or recipient
	frontend_url = get_frontend_base_url()
	admin_url = f"{frontend_url}/coordenacao"

	vinculo_display = solicitacao.get_tipo_vinculo_display()
	modulos_str = ", ".join(solicitacao.modulos) if solicitacao.modulos else "Não informado"
	doc_name = (
		os.path.basename(solicitacao.documento_comprobatorio.name) if solicitacao.documento_comprobatorio else "Não anexado"
	)

	subject = f"[Observatório Regional do Turismo] Nova Solicitação de Gestor — {solicitacao.protocolo}"

	plain_body = (
		f"Nova solicitação de cadastro de gestor recebida pelo portal Fale Conosco.\n\n"
		f"Protocolo: {solicitacao.protocolo}\n"
		f"Nome completo: {solicitacao.nome}\n"
		f"E-mail de contato: {solicitacao.email}\n"
		f"Telefone: {solicitacao.telefone}\n"
		f"Cargo: {solicitacao.cargo}\n"
		f"Órgão / Secretaria / Entidade: {solicitacao.orgao or 'Não informado'}\n"
		f"Tipo de vínculo: {vinculo_display}\n"
		f"Município informado: {solicitacao.cidade_nome or 'Não informado'}\n"
		f"IGR informada: {solicitacao.igr_nome or 'Não informado'}\n"
		f"Módulos desejados: {modulos_str}\n"
		f"Login sugerido: {solicitacao.username_sugerido or 'A definir pela coordenação'}\n"
		f"E-mail cadastrado para acesso: {solicitacao.email_cadastro or solicitacao.email}\n"
		f"Documento comprobatório: {doc_name}\n\n"
		f"Justificativa / Mensagem:\n{solicitacao.justificativa or 'Nenhuma justificativa adicional.'}\n\n"
		f"Analisar e aprovar/recusar no Painel da Coordenação Master:\n{admin_url}\n"
	)

	rows = "".join(
		[
			_table_row("Protocolo", solicitacao.protocolo, mono=True),
			_table_row("Nome completo", solicitacao.nome),
			_table_row("E-mail de contato", solicitacao.email),
			_table_row("Telefone", solicitacao.telefone),
			_table_row("Cargo", solicitacao.cargo),
			_table_row("Órgão / Entidade", solicitacao.orgao or "Não informado"),
			_table_row("Tipo de vínculo", vinculo_display),
			_table_row("Município informado", solicitacao.cidade_nome or "Não informado"),
			_table_row("IGR informada", solicitacao.igr_nome or "Não informado"),
			_table_row("Módulos desejados", modulos_str),
			_table_row("Login sugerido", solicitacao.username_sugerido or "A definir pela coordenação"),
			_table_row("E-mail para acesso", solicitacao.email_cadastro or solicitacao.email),
			_table_row("Documento comprobatório", doc_name),
		]
	)

	justificativa_html = html.escape(solicitacao.justificativa or "Nenhuma justificativa adicional.").replace(
		"\n", "<br>"
	)
	body_html = f"""\
<table style="width: 100%; border-collapse: collapse; margin: 12px 0 18px 0; font-size: 13px;">
  {rows}
</table>
<div style="background-color: #f4fcf4; border: 1px solid #d5ebd3; border-radius: 10px; padding: 14px 16px; margin-bottom: 20px;">
  <strong style="display: block; color: #1D5C1B; font-size: 13px; margin-bottom: 6px;">Justificativa / Mensagem</strong>
  <div style="font-size: 13px; color: #333;">{justificativa_html}</div>
</div>
<p style="text-align: center; margin: 22px 0 8px 0;">
  <a href="{html.escape(admin_url)}" style="display: inline-block; background-color: #006428; color: #ffffff; text-decoration: none; font-weight: bold; font-size: 14px; padding: 12px 24px; border-radius: 10px;">
    Analisar Solicitação na Coordenação Master
  </a>
</p>
"""

	html_body = _render_institutional_email(
		title=f"Nova Solicitação de Acesso — {solicitacao.protocolo}",
		intro_html="<p style='margin:0;'>Uma nova solicitação de credenciais de gestor foi enviada pelo portal <strong>Fale Conosco</strong> e aguarda validação no Painel da Coordenação Master.</p>",
		body_html=body_html,
		footer_note="Mensagem automática enviada pelo Observatório Regional do Turismo do Sul de Minas Gerais.",
	)

	msg = EmailMultiAlternatives(
		subject=subject,
		body=plain_body,
		from_email=from_email,
		to=[recipient],
		reply_to=[solicitacao.email],
	)
	msg.attach_alternative(html_body, "text/html")

	if solicitacao.documento_comprobatorio:
		try:
			doc_field = solicitacao.documento_comprobatorio
			if doc_field.size <= MAX_EMAIL_ATTACHMENT_BYTES:
				doc_field.open("rb")
				try:
					content = doc_field.read()
				finally:
					doc_field.close()
				mime_type, _ = mimetypes.guess_type(doc_name)
				msg.attach(doc_name, content, mime_type or "application/octet-stream")
		except Exception:
			logger.warning(
				"Não foi possível anexar documento da solicitação %s ao e-mail.", solicitacao.protocolo, exc_info=True
			)

	msg.send(fail_silently=False)
	return recipient


def send_request_approved_email(
	solicitacao,
	*,
	username: str,
	password: str,
	recipient_email: str,
	cidade_name: str | None = None,
	igr_name: str | None = None,
) -> str:
	"""Envia e-mail HTML + texto ao solicitante aprovado com usuário, senha inicial e tutorial de acesso."""
	from_email = settings.DEFAULT_FROM_EMAIL or getattr(
		settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com"
	)
	support_email = getattr(settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com")
	frontend_url = get_frontend_base_url()
	login_url = f"{frontend_url}/acesso"
	gestao_url = f"{frontend_url}/gestao"

	scopes = []
	if cidade_name:
		scopes.append(f"Município: {cidade_name}")
	if igr_name:
		scopes.append(f"IGR: {igr_name}")
	scope_label = " • ".join(scopes) if scopes else "Gestão Regional"

	subject = f"[Observatório Regional do Turismo] Acesso Aprovado — Credenciais do Portal ({solicitacao.protocolo})"

	plain_body = (
		f"Olá, {solicitacao.nome}!\n\n"
		f"Sua solicitação de acesso ao Portal de Gestão do Observatório Regional do Turismo "
		f"(protocolo {solicitacao.protocolo}) foi APROVADA pela coordenação.\n\n"
		f"=== SUAS CREDENCIAIS DE ACESSO ===\n"
		f"Portal de Login: {login_url}\n"
		f"Usuário (login): {username}\n"
		f"Senha inicial:   {password}\n"
		f"Vínculo ativo:   {scope_label}\n\n"
		f"=== TUTORIAL PASSO A PASSO DE COMO ACESSAR ===\n"
		f"1. Acesse o link do Portal de Acesso: {login_url}\n"
		f"2. Informe exatamente o Usuário e a Senha inicial indicados acima e clique em 'Entrar'.\n"
		f"3. Você será redirecionado automaticamente para o Painel de Gestão ({gestao_url}).\n"
		f"4. No painel, utilize as abas superiores para:\n"
		f"   - Atualizar descrição institucional, vínculos e galeria de fotos da sua Cidade ou IGR;\n"
		f"   - Publicar e editar Notícias, Eventos, Pontos Turísticos e Restaurantes/Estabelecimentos;\n"
		f"   - Enviar fotos de capa e galeria diretamente em cada cadastro.\n"
		f"5. Ao encerrar o uso em computadores compartilhados, clique sempre em 'Sair'.\n\n"
		f"Precisa de suporte ou deseja solicitar alteração de senha/vínculos? "
		f"Responda este e-mail ou escreva para {support_email}.\n"
	)

	credentials_rows = "".join(
		[
			_table_row("Protocolo", solicitacao.protocolo, mono=True),
			_table_row("Portal de Login", login_url),
			_table_row("Usuário (login)", username, mono=True),
			_table_row("Senha inicial", password, mono=True),
			_table_row("Vínculo liberado", scope_label),
		]
	)

	body_html = f"""\
<div style="background-color: #eaf4e9; border: 1px solid #b7dfb4; border-radius: 12px; padding: 16px 18px; margin-bottom: 20px;">
  <h3 style="margin: 0 0 10px 0; color: #006428; font-size: 16px;">Suas Credenciais de Acesso</h3>
  <table style="width: 100%; border-collapse: collapse; background-color: #ffffff; border-radius: 8px; overflow: hidden; font-size: 13px;">
    {credentials_rows}
  </table>
  <p style="text-align: center; margin: 18px 0 4px 0;">
    <a href="{html.escape(login_url)}" style="display: inline-block; background-color: #006428; color: #ffffff; text-decoration: none; font-weight: bold; font-size: 14px; padding: 12px 26px; border-radius: 10px;">
      Acessar o Portal de Gestão
    </a>
  </p>
</div>

<h3 style="margin: 0 0 10px 0; color: #1D5C1B; font-size: 16px;">Tutorial Rápido: Como Acessar e Usar o Portal</h3>
<ol style="margin: 0 0 18px 0; padding-left: 20px; font-size: 13.5px; color: #333;">
  <li style="margin-bottom: 8px;">
    <strong>Acesse a tela de login:</strong> abra <a href="{html.escape(login_url)}" style="color: #006428; font-weight: bold;">{html.escape(login_url)}</a> em seu navegador.
  </li>
  <li style="margin-bottom: 8px;">
    <strong>Informe suas credenciais:</strong> preencha o campo <em>Usuário</em> com <code>{html.escape(username)}</code> e informe a senha inicial exibida no quadro acima.
  </li>
  <li style="margin-bottom: 8px;">
    <strong>Navegue pelo Painel de Gestão:</strong> após o login, você será direcionado ao painel (<a href="{html.escape(gestao_url)}" style="color: #006428;">{html.escape(gestao_url)}</a>), onde poderá atualizar a descrição e fotos do seu município/IGR, gerenciar vínculos e cadastrar notícias, eventos, pontos turísticos e restaurantes/estabelecimentos.
  </li>
  <li style="margin-bottom: 8px;">
    <strong>Cadastre fotos de capa e galeria:</strong> ao criar ou editar qualquer item (Cidade, IGR, Evento, Notícia, Ponto Turístico ou Restaurante), utilize o bloco <em>Galeria de Imagens</em> para enviar fotos e escolher a imagem de capa exibida no site.
  </li>
  <li>
    <strong>Segurança:</strong> guarde suas credenciais em local seguro e clique em <em>Sair</em> ao finalizar o uso. Caso precise redefinir sua senha ou ajustar vínculos, entre em contato com a coordenação.
  </li>
</ol>
"""

	html_body = _render_institutional_email(
		title="Bem-vindo(a) ao Portal de Gestão!",
		intro_html=(
			f"<p style='margin:0;'>Olá, <strong>{html.escape(solicitacao.nome)}</strong>! "
			f"Sua solicitação de acesso (protocolo <strong>{html.escape(solicitacao.protocolo)}</strong>) "
			f"foi <strong>aprovada</strong> pela coordenação do Observatório Regional do Turismo.</p>"
		),
		body_html=body_html,
		footer_note=(
			f"Em caso de dúvidas ou suporte técnico, responda este e-mail ou entre em contato via "
			f"<a href='mailto:{html.escape(support_email)}' style='color:#006428;'>{html.escape(support_email)}</a>."
		),
	)

	msg = EmailMultiAlternatives(
		subject=subject,
		body=plain_body,
		from_email=from_email,
		to=[recipient_email],
		reply_to=[support_email],
	)
	msg.attach_alternative(html_body, "text/html")
	msg.send(fail_silently=False)
	return recipient_email


def send_request_denied_email(solicitacao, *, motivo: str = "") -> str:
	"""Envia notificação institucional ao solicitante caso a solicitação seja recusada."""
	recipient_email = (solicitacao.email_cadastro or solicitacao.email or "").strip()
	from_email = settings.DEFAULT_FROM_EMAIL or getattr(
		settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com"
	)
	support_email = getattr(settings, "CONTACT_NOTIFICATION_EMAIL", "observatoriodoturismomg@gmail.com")
	frontend_url = get_frontend_base_url()
	fale_conosco_url = f"{frontend_url}/fale-conosco"

	subject = f"[Observatório Regional do Turismo] Atualização da Solicitação {solicitacao.protocolo}"
	motivo_clean = (motivo or "").strip() or "Documentação ou dados institucionais insuficientes para validação."

	plain_body = (
		f"Olá, {solicitacao.nome}.\n\n"
		f"Informamos que a sua solicitação de acesso de gestor (protocolo {solicitacao.protocolo}) "
		f"não pôde ser aprovada neste momento.\n\n"
		f"Motivo / Observação da coordenação:\n{motivo_clean}\n\n"
		f"Você pode enviar uma nova solicitação com a documentação atualizada em: {fale_conosco_url}\n"
		f"Em caso de dúvidas, entre em contato pelo e-mail {support_email}.\n"
	)

	body_html = f"""\
<div style="background-color: #fff8f8; border: 1px solid #f5c2c3; border-radius: 10px; padding: 14px 16px; margin-bottom: 18px;">
  <strong style="display: block; color: #991b1b; font-size: 13px; margin-bottom: 6px;">Observação da Coordenação</strong>
  <div style="font-size: 13.5px; color: #333;">{html.escape(motivo_clean).replace(chr(10), "<br>")}</div>
</div>
<p style="font-size: 13.5px; color: #333;">
  Caso queira complementar os dados ou reenviar o documento comprobatório, acesse novamente o formulário em
  <a href="{html.escape(fale_conosco_url)}" style="color: #006428; font-weight: bold;">{html.escape(fale_conosco_url)}</a>.
</p>
"""

	html_body = _render_institutional_email(
		title=f"Atualização da Solicitação — {solicitacao.protocolo}",
		intro_html=(
			f"<p style='margin:0;'>Olá, <strong>{html.escape(solicitacao.nome)}</strong>. "
			f"Sua solicitação de acesso ao Portal de Gestão foi analisada pela coordenação e "
			f"não pôde ser aprovada neste momento.</p>"
		),
		body_html=body_html,
		footer_note=f"Dúvidas? Escreva para <a href='mailto:{html.escape(support_email)}' style='color:#006428;'>{html.escape(support_email)}</a>.",
	)

	msg = EmailMultiAlternatives(
		subject=subject,
		body=plain_body,
		from_email=from_email,
		to=[recipient_email],
		reply_to=[support_email],
	)
	msg.attach_alternative(html_body, "text/html")
	msg.send(fail_silently=False)
	return recipient_email

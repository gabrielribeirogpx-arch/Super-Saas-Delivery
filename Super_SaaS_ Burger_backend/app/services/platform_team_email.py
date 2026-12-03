from html import escape

from app.services.transactional_emails import LOGO_CID, EmailMessage

ROLES = {
    "support": ("Atendimento", "Acompanhe, assuma e responda aos chamados das lojas autorizadas."),
    "viewer": ("Consulta", "Acompanhe os chamados das lojas autorizadas em modo de leitura."),
}


def platform_team_message(*, name: str, role: str, url: str, invite: bool) -> EmailMessage:
    role_label, role_description = ROLES[role]
    first_name = name.strip().split(maxsplit=1)[0] if name.strip() else ""
    greeting = f"Olá, {first_name}!" if first_name else "Olá!"
    subject = "Seu convite para a Central de Operações | Fomizero" if invite else "Redefina sua senha da Central de Operações | Fomizero"
    title = "Você foi convidado para a Central de Operações" if invite else "Defina sua senha da Central de Operações"
    intro = (
        "A equipe do Fomizero convidou você para usar a Central de Operações. Aceite o convite e crie sua senha para ativar a conta."
        if invite else "Use o botão abaixo para definir uma senha para sua conta de operador."
    )
    action = "Aceitar convite" if invite else "Definir senha"
    validity = "3 dias" if invite else "15 minutos"
    notice = f"Este link é de uso único e expira em {validity}. Se você não esperava esta mensagem, pode ignorá-la."
    address = escape(url, quote=True)
    html = f"""<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f5f6fa;color:#182132;font-family:Arial,sans-serif">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all">{escape(title)}. Link válido por {validity}.</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#f5f6fa">
<tr><td align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="560" align="center"><tr><td><![endif]-->
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#ffffff"
 style="max-width:560px;border:1px solid #e3e8ef;border-top:4px solid #dc2626;border-radius:16px">
<tr><td style="padding:28px 24px 24px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0">
<tr><td align="center" style="text-align:center">
<img src="cid:{LOGO_CID}" alt="Fomizero" width="150" style="display:inline-block;margin:0 auto;width:150px;max-width:100%;height:auto;border:0">
<p style="margin:24px 0 8px;color:#a0182b;font-size:12px;font-weight:bold;letter-spacing:1px">EQUIPE FOMIZERO</p>
<h1 style="margin:0 0 20px;font-size:28px;line-height:1.2;color:#101828">{escape(title)}</h1>
</td></tr></table>
<p style="margin:0 0 6px;font-size:16px;line-height:1.55">{escape(greeting)}</p>
<p style="margin:0 0 20px;font-size:16px;line-height:1.55;color:#475467">{escape(intro)}</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#fff4f5" style="border-radius:10px">
<tr><td style="padding:14px 16px">
<p style="margin:0 0 4px;color:#933044;font-size:12px;font-weight:bold">PERFIL DE ACESSO</p>
<p style="margin:0 0 4px;color:#182132;font-weight:bold;font-size:16px">{role_label}</p>
<p style="margin:0;color:#475467;line-height:1.5;font-size:14px">{role_description}</p>
</td></tr></table>
<table role="presentation" cellspacing="0" cellpadding="0" width="100%">
<tr><td align="center" style="padding:22px 0 14px">
<table role="presentation" cellspacing="0" cellpadding="0" align="center">
<tr><td bgcolor="#b91c1c" style="border-radius:8px">
<a href="{address}" style="display:inline-block;border:1px solid #b91c1c;border-radius:8px;padding:13px 20px;background:#b91c1c;color:#ffffff;font-size:16px;font-weight:bold;text-decoration:none">{action}</a>
</td></tr></table>
</td></tr></table>
<p style="margin:0 0 18px;font-size:14px;line-height:1.55;color:#475467">{notice}</p>
<p style="margin:0;padding-top:16px;border-top:1px solid #e3e8ef;color:#667085;font-size:13px;line-height:1.55">Se o botão não funcionar, copie e cole este endereço no navegador:</p>
<p style="margin:5px 0 0;font-size:13px;line-height:1.55;overflow-wrap:anywhere;word-break:break-all"><a href="{address}" style="color:#a0182b">{address}</a></p>
</td></tr></table>
<!--[if mso]></td></tr></table><![endif]-->
<p style="margin:14px 0 0;font-size:12px;color:#667085">Fomizero · Mensagem automática da Central de Operações</p>
</td></tr></table>
</body></html>"""
    text = "\n\n".join((
        greeting, title, intro, f"Perfil de acesso: {role_label}\n{role_description}",
        f"{action}:\n{url}", notice, "Fomizero · Mensagem automática da Central de Operações",
    ))
    return EmailMessage(subject=subject, html=html, text=text)

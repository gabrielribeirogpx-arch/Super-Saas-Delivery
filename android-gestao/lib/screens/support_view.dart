import 'dart:async';

import 'package:flutter/material.dart';

import '../services/management_api.dart';

const _ink = Color(0xff0f172a);
const _muted = Color(0xff475569);
const _rose = Color(0xffbe123c);
const _surface = Color(0xfff8fafc);

const _statuses = {
  'open': ('Aberto', Color(0xffe0f2fe), Color(0xff075985)),
  'in_progress': ('Em atendimento', Color(0xffe0e7ff), Color(0xff3730a3)),
  'waiting_customer': (
    'Aguardando sua resposta',
    Color(0xfffef3c7),
    Color(0xff92400e),
  ),
  'waiting_partner': (
    'Aguardando parceiro',
    Color(0xffede9fe),
    Color(0xff5b21b6),
  ),
  'resolved': ('Resolvido', Color(0xffdcfce7), Color(0xff166534)),
};

typedef _Row = Map<String, dynamic>;

List<_Row> _rows(_Row payload, String key) =>
    (payload[key] as List? ?? const []).cast<_Row>();

String _protocol(int id) => 'FZ-${id.toString().padLeft(6, '0')}';

DateTime? _date(Object? raw) {
  if (raw is! String) return null;
  final zoned = RegExp(r'Z$|[+-]\d{2}:?\d{2}$').hasMatch(raw);
  return DateTime.tryParse(zoned ? raw : '${raw}Z');
}

String? _wait(_Row item, DateTime now) {
  final created = _date(item['created_at']);
  if (created == null) return null;
  final replied = _date(item['first_response_at']);
  final closed = _date(item['first_resolution_at']);
  final answered =
      replied != null && (closed == null || !closed.isBefore(replied));
  final end = answered ? replied : closed;
  final minutes = (end ?? now).difference(created).inMinutes.clamp(0, 1 << 30);
  final duration = minutes == 0
      ? 'Menos de 1 min'
      : [
          if (minutes >= 1440) '${minutes ~/ 1440}d',
          if (minutes >= 60) '${(minutes ~/ 60) % 24}h',
          '${minutes % 60} min',
        ].join(' ');
  return '${answered
      ? 'Primeira resposta em'
      : closed != null
      ? 'Encerrado em'
      : 'Aguardando primeira resposta'} · $duration';
}

Widget _badge(Object? status) {
  final (label, background, foreground) =
      _statuses[status] ?? ('Situação indisponível', _surface, _muted);
  return DecoratedBox(
    decoration: BoxDecoration(
      color: background,
      borderRadius: BorderRadius.circular(24),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      child: Text(
        label,
        style: TextStyle(
          color: foreground,
          fontSize: 12,
          fontWeight: FontWeight.w600,
        ),
      ),
    ),
  );
}

Widget _metadata(_Row item, DateTime now) {
  final wait = _wait(item, now);
  return Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        'Protocolo ${_protocol(item['id'] as int)}',
        style: const TextStyle(color: _muted, fontSize: 13),
      ),
      if (wait != null) ...[
        const SizedBox(height: 6),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Icon(Icons.schedule, size: 16, color: _muted),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                wait,
                style: const TextStyle(color: _muted, fontSize: 13),
              ),
            ),
          ],
        ),
      ],
    ],
  );
}

class SupportView extends StatefulWidget {
  const SupportView({super.key, required this.api});
  final ManagementApi api;

  @override
  State<SupportView> createState() => _SupportViewState();
}

class _SupportViewState extends State<SupportView> {
  final _cases = <_Row>[];
  final _messages = <_Row>[];
  final _reply = TextEditingController();
  _Row? _detail;
  int? _selected, _nextCase, _nextMessage;
  bool _loading = false, _sending = false;
  String? _error;
  late final Timer _clock;

  @override
  void initState() {
    super.initState();
    _clock = Timer.periodic(
      const Duration(seconds: 30),
      (_) => setState(() {}),
    );
    unawaited(_load());
  }

  @override
  void dispose() {
    _clock.cancel();
    _reply.dispose();
    super.dispose();
  }

  Future<void> _load({int? before}) async {
    if (_loading) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    final selected = _selected;
    try {
      final data = selected == null
          ? await widget.api.supportCases(before: before)
          : await widget.api.supportCase(selected, before: before);
      if (!mounted || selected != _selected) return;
      setState(() {
        if (selected == null) {
          if (before == null) _cases.clear();
          _cases.addAll(_rows(data, 'cases'));
          _nextCase = data['next_before'] as int?;
        } else {
          _detail = data;
          if (before == null) _messages.clear();
          _messages.addAll(_rows(data, 'messages'));
          _nextMessage = data['next_before'] as int?;
        }
      });
      if (selected != null && before == null) {
        final read = _messages
            .where((item) => item['visibility'] == 'support')
            .firstOrNull;
        if (read != null) {
          unawaited(
            widget.api
                .readSupportCase(selected, read['id'] as int)
                .catchError((Object _) {}),
          );
        }
      }
    } catch (_) {
      if (mounted && selected == _selected)
        setState(() => _error = 'Não foi possível carregar. Tente novamente.');
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _open(int id) async {
    setState(() {
      _selected = id;
      _detail = null;
      _messages.clear();
      _nextMessage = null;
      _reply.clear();
    });
    await _load();
  }

  Future<void> _send() async {
    final note = _reply.text.trim();
    final id = _selected;
    if (id == null || note.isEmpty || _sending || _loading) return;
    setState(() {
      _sending = true;
      _error = null;
    });
    try {
      await widget.api.replySupportCase(id, note);
      if (!mounted) return;
      _reply.clear();
      await _load();
    } catch (_) {
      if (mounted)
        setState(
          () => _error =
              'Não foi possível enviar. Atualize a conversa e tente novamente.',
        );
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _create() async {
    final id = await showDialog<int>(
      context: context,
      builder: (_) => _CreateCase(api: widget.api),
    );
    if (id != null && mounted) await _open(id);
  }

  void _back() {
    if (_loading || _sending) return;
    setState(() {
      _selected = null;
      _detail = null;
    });
    unawaited(_load());
  }

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final detail = _detail;
    final inConversation = _selected != null;
    final busy = _loading || _sending;
    return PopScope(
      canPop: !inConversation,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && inConversation) _back();
      },
      child: Scaffold(
        backgroundColor: _surface,
        appBar: AppBar(
          title: Text(
            inConversation ? 'Conversa do chamado' : 'Central de Ajuda',
          ),
          leading: inConversation
              ? BackButton(onPressed: busy ? () {} : _back)
              : null,
          actions: [
            IconButton(
              tooltip: 'Atualizar',
              onPressed: busy ? null : () => _load(),
              icon: const Icon(Icons.refresh),
            ),
          ],
        ),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 720),
              child: RefreshIndicator(
                onRefresh: busy ? () async {} : _load,
                child: ListView(
                  physics: const AlwaysScrollableScrollPhysics(),
                  padding: const EdgeInsets.all(16),
                  children: [
                    if (_loading) const LinearProgressIndicator(),
                    if (_error != null)
                      Padding(
                        padding: const EdgeInsets.symmetric(vertical: 10),
                        child: Text(
                          _error!,
                          style: const TextStyle(color: _rose),
                        ),
                      ),
                    if (!inConversation) ...[
                      Align(
                        alignment: Alignment.centerLeft,
                        child: FilledButton.icon(
                          onPressed: busy ? null : _create,
                          icon: const Icon(Icons.add),
                          label: const Text('Abrir chamado'),
                        ),
                      ),
                      const SizedBox(height: 10),
                      if (!_loading && _cases.isEmpty && _error == null)
                        const Text('Nenhum chamado por aqui.'),
                      for (final item in _cases)
                        Card(
                          color: Colors.white,
                          margin: const EdgeInsets.only(bottom: 10),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(12),
                            onTap: busy ? null : () => _open(item['id'] as int),
                            child: Padding(
                              padding: const EdgeInsets.all(14),
                              child: Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  const Icon(
                                    Icons.chat_bubble_outline,
                                    color: _rose,
                                  ),
                                  const SizedBox(width: 12),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Text(
                                          item['subject'] as String,
                                          style: const TextStyle(
                                            fontWeight: FontWeight.w700,
                                            color: _ink,
                                          ),
                                        ),
                                        const SizedBox(height: 8),
                                        _badge(item['status']),
                                        const SizedBox(height: 10),
                                        _metadata(item, now),
                                      ],
                                    ),
                                  ),
                                  const Icon(
                                    Icons.chevron_right,
                                    color: _muted,
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      if (_nextCase != null)
                        OutlinedButton(
                          onPressed: busy
                              ? null
                              : () => _load(before: _nextCase),
                          child: const Text('Carregar chamados anteriores'),
                        ),
                    ],
                    if (inConversation && detail != null) ...[
                      Card(
                        color: Colors.white,
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                detail['subject'] as String,
                                style: Theme.of(context).textTheme.titleLarge,
                              ),
                              const SizedBox(height: 8),
                              _badge(detail['status']),
                              if (detail['order_reference']
                                  case final String reference) ...[
                                const SizedBox(height: 8),
                                Text('Pedido $reference'),
                              ],
                              const Divider(height: 24),
                              _metadata(detail, now),
                            ],
                          ),
                        ),
                      ),
                      if (_nextMessage != null)
                        TextButton(
                          onPressed: busy
                              ? null
                              : () => _load(before: _nextMessage),
                          child: const Text('Carregar mensagens anteriores'),
                        ),
                      for (final message in _messages.reversed)
                        _message(context, message),
                      if (detail['status'] != 'resolved') ...[
                        const SizedBox(height: 12),
                        TextField(
                          controller: _reply,
                          enabled: !_sending,
                          minLines: 2,
                          maxLines: 5,
                          maxLength: 2000,
                          onChanged: (_) => setState(() {}),
                          decoration: const InputDecoration(
                            labelText: 'Sua resposta',
                            border: OutlineInputBorder(),
                            filled: true,
                            fillColor: Colors.white,
                          ),
                        ),
                        Align(
                          alignment: Alignment.centerLeft,
                          child: FilledButton.icon(
                            onPressed: busy || _reply.text.trim().isEmpty
                                ? null
                                : _send,
                            icon: const Icon(Icons.send_outlined),
                            label: Text(
                              _sending ? 'Enviando…' : 'Enviar resposta',
                            ),
                          ),
                        ),
                      ],
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _message(BuildContext context, _Row message) {
    final support = message['visibility'] == 'support';
    final date = _date(message['created_at'])?.toLocal();
    final localizations = MaterialLocalizations.of(context);
    return Align(
      alignment: support ? Alignment.centerLeft : Alignment.centerRight,
      child: FractionallySizedBox(
        widthFactor: .94,
        child: Card(
          color: support ? Colors.white : const Color(0xfffff1f2),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (support)
                      const Icon(Icons.support_agent, size: 16, color: _rose),
                    Text(
                      support ? 'Suporte Fomizero' : 'Restaurante',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    if (date != null)
                      Text(
                        '${localizations.formatShortDate(date)} · ${localizations.formatTimeOfDay(TimeOfDay.fromDateTime(date))}',
                        style: const TextStyle(fontSize: 12, color: _muted),
                      ),
                  ],
                ),
                const SizedBox(height: 8),
                SelectableText(message['note'] as String),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class _CreateCase extends StatefulWidget {
  const _CreateCase({required this.api});
  final ManagementApi api;

  @override
  State<_CreateCase> createState() => _CreateCaseState();
}

class _CreateCaseState extends State<_CreateCase> {
  final _form = GlobalKey<FormState>();
  String _subject = '', _note = '', _reference = '';
  bool _sending = false, _failed = false;

  Future<void> _submit() async {
    if (_sending || !_form.currentState!.validate()) return;
    _form.currentState!.save();
    setState(() {
      _sending = true;
      _failed = false;
    });
    try {
      final id = await widget.api.createSupportCase(
        _subject.trim(),
        _note.trim(),
        _reference.trim(),
      );
      if (mounted) Navigator.pop(context, id);
    } catch (_) {
      if (mounted)
        setState(() {
          _sending = false;
          _failed = true;
        });
    }
  }

  String? _required(String? value) =>
      value == null || value.trim().isEmpty ? 'Preencha este campo.' : null;

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_sending,
    child: AlertDialog(
      title: const Text('Abrir chamado'),
      scrollable: true,
      content: Form(
        key: _form,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextFormField(
              enabled: !_sending,
              maxLength: 160,
              decoration: const InputDecoration(labelText: 'Assunto'),
              validator: _required,
              onSaved: (value) => _subject = value ?? '',
            ),
            TextFormField(
              enabled: !_sending,
              maxLength: 64,
              decoration: const InputDecoration(
                labelText: 'ID do pedido (opcional)',
              ),
              onSaved: (value) => _reference = value ?? '',
            ),
            TextFormField(
              enabled: !_sending,
              maxLength: 2000,
              minLines: 2,
              maxLines: 5,
              decoration: const InputDecoration(
                labelText: 'Como podemos ajudar?',
              ),
              validator: _required,
              onSaved: (value) => _note = value ?? '',
            ),
            if (_failed)
              const Text(
                'Não foi possível abrir o chamado. Tente novamente.',
                style: TextStyle(color: _rose),
              ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _sending ? null : () => Navigator.pop(context),
          child: const Text('Cancelar'),
        ),
        FilledButton(
          onPressed: _sending ? null : _submit,
          child: Text(_sending ? 'Enviando…' : 'Enviar chamado'),
        ),
      ],
    ),
  );
}

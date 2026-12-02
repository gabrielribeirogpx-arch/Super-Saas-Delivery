import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fomizero_gestao/screens/support_view.dart';
import 'package:fomizero_gestao/services/management_api.dart';

class _SupportApi extends ManagementApi {
  _SupportApi() : super(Uri.parse('https://support.example'));

  final ticket = <String, dynamic>{
    'id': 2,
    'subject': 'Pedido ausente',
    'status': 'open',
    'created_at': '2026-12-02T15:00:00Z',
    'first_response_at': '2026-12-02T15:25:00Z',
  };

  String? sent;
  int? read;

  @override
  Future<Map<String, dynamic>> supportCases({int? before}) async => {
    'cases': [ticket],
  };

  @override
  Future<Map<String, dynamic>> supportCase(int id, {int? before}) async => {
    ...ticket,
    'messages': [
      {'id': 8, 'visibility': 'support', 'note': 'Vamos verificar.'},
    ],
  };

  @override
  Future<void> replySupportCase(int id, String note) async {
    sent = note;
  }

  @override
  Future<void> readSupportCase(int id, int eventId) async {
    read = eventId;
  }
}

void main() {
  testWidgets('mostra protocolo e espera, abre conversa e envia resposta', (
    tester,
  ) async {
    final api = _SupportApi();
    await tester.pumpWidget(MaterialApp(home: SupportView(api: api)));
    await tester.pumpAndSettle();
    expect(find.text('Protocolo FZ-000002'), findsOneWidget);
    expect(find.text('Primeira resposta em · 25 min'), findsOneWidget);

    await tester.tap(find.text('Pedido ausente'));
    await tester.pumpAndSettle();
    expect(find.text('Conversa do chamado'), findsOneWidget);
    expect(find.text('Suporte Fomizero'), findsOneWidget);
    expect(api.read, 8);
    await tester.enterText(find.byType(TextField), 'Pedido 123');
    await tester.pumpAndSettle();
    await tester.tap(find.text('Enviar resposta'));
    await tester.pumpAndSettle();
    expect(api.sent, 'Pedido 123');
    await tester.pumpWidget(const SizedBox.shrink());
  });
}

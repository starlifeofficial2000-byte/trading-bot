import 'package:flutter_test/flutter_test.dart';
import 'package:signals_app/main.dart';

void main() {
  test('price and status helpers', () {
    expect(fmt(1.270123), '1.27012');
    expect(fmt(null), '–');
    expect(statusColor('BUY STOP'), green);
    expect(statusColor('SELL'), red);
    expect(statusColor('WAIT'), amber);
  });
}

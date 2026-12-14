// Live GBP/USD candlestick chart with the trade plan and past alerts drawn on it.
//
//  - Candles: last 24 hours (15m), 20 days (4H) or ~4 months (daily) from your server.
//  - The last candle is the one still forming: it moves with the live price (every 2.5 minutes).
//  - Blue dashed line: live price.
//  - When there is a trade: white line = entry, red = stop loss, green = take profit.
//  - Arrows: every 🚨 signal (solid) and 👀 heads-up (outline) the server found,
//    green up = BUY, red down = SELL, placed on the candle where it happened.

import 'dart:async';
import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import 'main.dart';

class ChartCard extends StatefulWidget {
  const ChartCard({super.key});
  @override
  State<ChartCard> createState() => _ChartCardState();
}

class _ChartCardState extends State<ChartCard> {
  String tf = '15min';
  Map<String, dynamic>? data;
  String error = '';
  Timer? timer;
  StreamSubscription? sub;

  @override
  void initState() {
    super.initState();
    _load();
    timer = Timer.periodic(const Duration(seconds: 30), (_) => _load());
    sub = Api.instance.onNewAlert.stream.listen((_) => _load());
    tickSub = Api.instance.ticks.stream.listen(_onTick);
  }

  StreamSubscription? tickSub;
  String liveLabel = '';

  /// Move the last candle (or start a new one) with each live price.
  void _onTick((double, double, bool) tick) {
    final (p, t, streaming) = tick;
    final d = data;
    if (d == null || !mounted) return;
    final rows = (d['candles'] as List?) ?? [];
    if (rows.isEmpty) return;
    final step = rows.length > 1
        ? (rows[1][0] as num) - (rows[0][0] as num)
        : 900;
    final last = rows.last as List;
    final lastT = (last[0] as num).toDouble();
    if (t >= lastT + step) {
      final start = lastT + step * ((t - lastT) ~/ step);
      // big gap (weekend): wait for the next reload
      if (start - lastT > step * 3) return;
      rows.add([start.toInt(), p, p, p, p]);
      d['forming'] = true;
      if (rows.length > 200) rows.removeAt(0);
    } else if (d['forming'] == true && t >= lastT) {
      last[2] = math.max((last[2] as num).toDouble(), p);
      last[3] = math.min((last[3] as num).toDouble(), p);
      last[4] = p;
    }
    d['live_price'] = p;
    final tm = DateTime.fromMillisecondsSinceEpoch((t * 1000).round());
    String two(int n) => n.toString().padLeft(2, '0');
    setState(
      () => liveLabel =
          '${streaming ? '● live' : '● every 2.5 min'} ${two(tm.hour)}:${two(tm.minute)}:${two(tm.second)}',
    );
  }

  @override
  void dispose() {
    timer?.cancel();
    sub?.cancel();
    tickSub?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final d = await Api.instance.chart(tf);
      if (!mounted) return;
      setState(() {
        data = d;
        error = '';
      });
    } on LoggedOut {
      // the main screen sends you back to the login page
    } catch (e) {
      if (mounted) setState(() => error = '$e'.replaceFirst('Exception: ', ''));
    }
  }

  @override
  Widget build(BuildContext context) {
    final candles = ((data?['candles'] as List?) ?? [])
        .map((r) => Candle.fromRow(r as List))
        .toList();
    return Card(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(8, 12, 8, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Padding(
                  padding: EdgeInsets.only(left: 8),
                  child: Text(
                    'Chart',
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                if (liveLabel.isNotEmpty || data?['live_time'] != null)
                  Padding(
                    padding: const EdgeInsets.only(left: 8),
                    child: Text(
                      liveLabel.isNotEmpty
                          ? liveLabel
                          : '● ${hms(data!['live_time'])}',
                      style: const TextStyle(
                        color: Color(0xFF60A5FA),
                        fontSize: 12,
                      ),
                    ),
                  ),
                const Spacer(),
                SegmentedButton<String>(
                  showSelectedIcon: false,
                  style: const ButtonStyle(
                    visualDensity: VisualDensity.compact,
                  ),
                  segments: const [
                    ButtonSegment(value: '15min', label: Text('15m')),
                    ButtonSegment(value: '4h', label: Text('4H')),
                    ButtonSegment(value: '1day', label: Text('1D')),
                  ],
                  selected: {tf},
                  onSelectionChanged: (v) {
                    setState(() {
                      tf = v.first;
                      data = null;
                    });
                    _load();
                  },
                ),
              ],
            ),
            const SizedBox(height: 8),
            SizedBox(
              height: 300,
              child: error.isNotEmpty
                  ? Center(child: Text(error, textAlign: TextAlign.center))
                  : data == null
                  ? const Center(child: CircularProgressIndicator())
                  : candles.isEmpty
                  ? const Center(
                      child: Text(
                        'No candles yet: the server loads them at the next check.',
                        textAlign: TextAlign.center,
                      ),
                    )
                  : CustomPaint(
                      size: Size.infinite,
                      painter: ChartPainter(
                        candles: candles,
                        live: (data!['live_price'] as num?)?.toDouble(),
                        plan: (data!['plan'] as Map?) ?? {},
                        markers: ((data!['markers'] as List?) ?? [])
                            .cast<Map>(),
                        forming: data!['forming'] == true,
                      ),
                    ),
            ),
            const Padding(
              padding: EdgeInsets.fromLTRB(8, 6, 8, 0),
              child: Wrap(
                spacing: 12,
                children: [
                  _Key(color: green, text: '▲ buy'),
                  _Key(color: red, text: '▼ sell'),
                  _Key(color: amber, text: '△ heads-up'),
                  _Key(color: Color(0xFF60A5FA), text: '- - live'),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

String hms(String iso) {
  final t = DateTime.parse(iso).toLocal();
  String two(int n) => n.toString().padLeft(2, '0');
  return '${two(t.hour)}:${two(t.minute)}';
}

class _Key extends StatelessWidget {
  const _Key({required this.color, required this.text});
  final Color color;
  final String text;
  @override
  Widget build(BuildContext context) =>
      Text(text, style: TextStyle(color: color, fontSize: 12));
}

class Candle {
  Candle(this.time, this.open, this.high, this.low, this.close);
  final int time; // seconds since 1970, UTC, candle open time
  final double open, high, low, close;

  factory Candle.fromRow(List r) => Candle(
    (r[0] as num).toInt(),
    (r[1] as num).toDouble(),
    (r[2] as num).toDouble(),
    (r[3] as num).toDouble(),
    (r[4] as num).toDouble(),
  );
}

/// Index of the candle a moment in time falls in, or null if it is off the chart.
int? candleIndexAt(List<Candle> candles, int t) {
  if (candles.isEmpty || t < candles.first.time) return null;
  final step = candles.length > 1 ? candles[1].time - candles[0].time : 900;
  for (var i = candles.length - 1; i >= 0; i--) {
    if (candles[i].time <= t) {
      // an alert after the last closed candle belongs on the last one
      return (i == candles.length - 1 || t < candles[i].time + step) ? i : null;
    }
  }
  return null;
}

class ChartPainter extends CustomPainter {
  ChartPainter({
    required this.candles,
    required this.live,
    required this.plan,
    required this.markers,
    this.forming = false,
  });
  final bool forming; // last candle is still open
  final List<Candle> candles;
  final double? live;
  final Map plan;
  final List<Map> markers;

  static const axisW = 62.0;
  static const timeH = 16.0;

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width - axisW, h = size.height - timeH;
    final status = (plan['status'] ?? 'WAIT') as String;
    final lines = <(double, Color, String)>[
      if (live != null) (live!, const Color(0xFF60A5FA), 'live'),
      if (status != 'WAIT' && plan['entry'] != null) ...[
        ((plan['entry'] as num).toDouble(), Colors.white, 'entry'),
        if (plan['stop_loss'] != null)
          ((plan['stop_loss'] as num).toDouble(), red, 'SL'),
        if (plan['take_profit'] != null)
          ((plan['take_profit'] as num).toDouble(), green, 'TP'),
      ],
    ];

    var lo = candles.map((c) => c.low).reduce(math.min);
    var hi = candles.map((c) => c.high).reduce(math.max);
    for (final l in lines) {
      lo = math.min(lo, l.$1);
      hi = math.max(hi, l.$1);
    }
    final pad = (hi - lo) * 0.08 + 0.00005;
    lo -= pad;
    hi += pad;
    double y(double p) => h - (p - lo) / (hi - lo) * h;
    final slot = w / candles.length;
    double x(int i) => slot * i + slot / 2;

    // grid + price axis
    final grid = Paint()
      ..color = Colors.white.withValues(alpha: 0.07)
      ..strokeWidth = 1;
    for (var k = 0; k <= 4; k++) {
      final p = lo + (hi - lo) * k / 4;
      canvas.drawLine(Offset(0, y(p)), Offset(w, y(p)), grid);
      _text(canvas, p.toStringAsFixed(5), Offset(w + 4, y(p) - 7), Colors.grey);
    }

    // time labels (local time)
    final daily =
        candles.length > 1 && candles[1].time - candles[0].time >= 86400;
    for (var i = 0; i < candles.length; i += math.max(1, candles.length ~/ 4)) {
      final t = DateTime.fromMillisecondsSinceEpoch(candles[i].time * 1000);
      final label =
          daily ||
              candles.length > 1 && candles[1].time - candles[0].time >= 14400
          ? '${t.day}/${t.month}'
          : '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';
      _text(canvas, label, Offset(x(i) - 14, h + 2), Colors.grey);
    }

    // candles
    final bodyW = math.max(1.0, slot * 0.65);
    for (var i = 0; i < candles.length; i++) {
      final c = candles[i];
      final up = c.close >= c.open;
      final open = forming && i == candles.length - 1;
      final paint = Paint()
        ..color = (up ? green : red).withValues(alpha: open ? 0.6 : 1);
      canvas.drawLine(
        Offset(x(i), y(c.high)),
        Offset(x(i), y(c.low)),
        paint..strokeWidth = 1,
      );
      final top = y(math.max(c.open, c.close)),
          bot = y(math.min(c.open, c.close));
      canvas.drawRect(
        Rect.fromLTRB(
          x(i) - bodyW / 2,
          top,
          x(i) + bodyW / 2,
          math.max(bot, top + 1),
        ),
        paint,
      );
    }

    // live price and trade plan lines
    for (final (price, color, label) in lines) {
      _dashed(canvas, y(price), w, color);
      final r = Rect.fromLTWH(w, y(price) - 8, axisW, 16);
      canvas.drawRect(r, Paint()..color = color);
      _text(
        canvas,
        label == 'live'
            ? price.toStringAsFixed(5)
            : '$label ${price.toStringAsFixed(4)}',
        Offset(w + 3, y(price) - 7),
        Colors.black,
      );
    }

    // arrows for past signals and heads-ups
    for (final m in markers) {
      final i = candleIndexAt(candles, (m['time'] as num).toInt());
      if (i == null) continue;
      final buy = '${m['side'] ?? m['status']}'.startsWith('BUY');
      final signal = m['kind'] == 'signal';
      final color = signal ? (buy ? green : red) : amber;
      final c = candles[i];
      final tipY = buy ? y(c.low) + 4 : y(c.high) - 4;
      final dir = buy
          ? 1.0
          : -1.0; // arrow sits under the candle for a buy, above for a sell
      const s = 7.0;
      final path = Path()
        ..moveTo(x(i), tipY)
        ..lineTo(x(i) - s, tipY + dir * s * 1.6)
        ..lineTo(x(i) + s, tipY + dir * s * 1.6)
        ..close();
      canvas.drawPath(
        path,
        Paint()
          ..color = color
          ..style = signal ? PaintingStyle.fill : PaintingStyle.stroke
          ..strokeWidth = 2,
      );
    }
  }

  void _dashed(Canvas canvas, double yy, double w, Color color) {
    final p = Paint()
      ..color = color
      ..strokeWidth = 1;
    for (double xx = 0; xx < w; xx += 8) {
      canvas.drawLine(Offset(xx, yy), Offset(math.min(xx + 4, w), yy), p);
    }
  }

  void _text(Canvas canvas, String s, Offset at, Color color) {
    final tp = TextPainter(
      text: TextSpan(
        text: s,
        style: TextStyle(color: color, fontSize: 10),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    tp.paint(canvas, at);
  }

  @override
  bool shouldRepaint(ChartPainter old) => true;
}

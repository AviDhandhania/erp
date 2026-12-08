// Copyright (c) 2026, Clothing ERP Contributors. All rights reserved.
// Use of this source code is governed by a MIT-style license.

import 'package:meta/meta.dart';

/// Fulfillment task summary for picking, packing, and dispatch work queues.
@immutable
class FulfillmentTaskModel {
  final String taskType; // 'pick' | 'pack' | 'dispatch'
  final String name; // Document identifier (e.g. PICK-2026-0001 or DN-2026-0001)
  final String customer;
  final String customerName;
  final String warehouse;
  final String status; // 'Draft' | 'Open' | 'Completed' | 'Cancelled'

  String get referenceDoc => _referenceDoc ?? name;
  String? get wave => _wave ?? waveId;
  int get totalItems => totalQty;
  int get pickedItems => pickedQty;
  int get remainingItems => (totalQty - pickedQty) < 0 ? 0 : (totalQty - pickedQty);
  bool get isComplete => totalQty > 0 && pickedQty >= totalQty;
  final int totalQty;
  final int pickedQty;
  final double progressPercent;
  final String? waveId;
  final String? _wave;
  final String? _referenceDoc;
  final String? routeId;
  final bool hasShortage;
  final DateTime? deliveryDate;

  const FulfillmentTaskModel({
    String? taskType,
    required this.name,
    String? customer,
    String? customerName,
    required this.warehouse,
    required this.status,
    int? totalQty,
    int? totalItems,
    int? pickedQty,
    int? pickedItems,
    this.progressPercent = 0.0,
    this.waveId,
    String? wave,
    String? referenceDoc,
    this.routeId,
    this.hasShortage = false,
    this.deliveryDate,
  })  : taskType = taskType ?? 'pick',
        customer = customer ?? '',
        customerName = customerName ?? '',
        totalQty = totalQty ?? totalItems ?? 0,
        pickedQty = pickedQty ?? pickedItems ?? 0,
        _wave = wave,
        _referenceDoc = referenceDoc;

  bool get isCompleted => status == 'Completed' || (totalQty > 0 && pickedQty >= totalQty);
  bool get isOpen => status == 'Open' || status == 'Draft';

  factory FulfillmentTaskModel.fromJson(Map<String, dynamic> json) {
    final tQty = (json['total_qty'] as num?)?.toInt() ?? 0;
    final pQty = (json['picked_qty'] as num?)?.toInt() ?? 0;
    final progress = tQty > 0 ? (pQty / tQty) * 100.0 : 0.0;

    return FulfillmentTaskModel(
      taskType: json['task_type'] as String? ?? 'pick',
      name: json['name'] as String? ?? '',
      customer: json['customer'] as String? ?? '',
      customerName: json['customer_name'] as String? ?? '',
      warehouse: json['warehouse'] as String? ?? '',
      status: json['status'] as String? ?? 'Draft',
      totalQty: tQty,
      pickedQty: pQty,
      progressPercent: (json['progress_percent'] as num?)?.toDouble() ?? progress,
      waveId: json['wave_id'] as String?,
      routeId: json['route_id'] as String?,
      hasShortage: json['has_shortage'] as bool? ?? false,
      deliveryDate: DateTime.tryParse(json['delivery_date'] as String? ?? ''),
    );
  }

  Map<String, dynamic> toJson() => {
    'task_type': taskType,
    'name': name,
    'customer': customer,
    'customer_name': customerName,
    'warehouse': warehouse,
    'status': status,
    'total_qty': totalQty,
    'picked_qty': pickedQty,
    'progress_percent': progressPercent,
    'wave_id': waveId,
    'route_id': routeId,
    'has_shortage': hasShortage,
    'delivery_date': deliveryDate?.toIso8601String().substring(0, 10),
  };
}

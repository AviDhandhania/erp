// Copyright (c) 2026, Clothing ERP Contributors. All rights reserved.
// Use of this source code is governed by a MIT-style license.

import 'package:meta/meta.dart';

/// Package measurement and carton identity model for packing slips.
@immutable
typedef PackingModel = PackingPackageModel;

class PackageItemModel {
  final String itemCode;
  final num qty;
  const PackageItemModel({required this.itemCode, required this.qty});
  Map<String, dynamic> toJson() => {'item_code': itemCode, 'qty': qty};
}

class PackingPackageModel {
  final String? packingSlipName; // Created Packing Slip name (e.g. PS-2026-0001)
  final String deliveryNote;
  final int fromCaseNo;
  final int toCaseNo;
  final String packageBarcode;
  final double grossWeightPkg;
  final double netWeightPkg;
  final double? length;
  final double? width;
  final double? height;
  final String dimensionUom; // 'cm' | 'inch'
  final List<dynamic> items;

  const PackingPackageModel({
    String? packingSlipName,
    String? packageId,
    String? deliveryNote,
    this.fromCaseNo = 1,
    this.toCaseNo = 1,
    String? packageBarcode,
    String? cartonBarcode,
    String? packageType,
    double? grossWeightPkg,
    double? grossWeight,
    double? netWeightPkg,
    double? netWeight,
    this.length,
    this.width,
    this.height,
    this.dimensionUom = 'cm',
    this.items = const [],
  }) : packingSlipName = packingSlipName ?? packageId,
       deliveryNote = deliveryNote ?? '',
       packageBarcode = packageBarcode ?? cartonBarcode ?? packageId ?? '',
       grossWeightPkg = grossWeightPkg ?? grossWeight ?? 0.0,
       netWeightPkg = netWeightPkg ?? netWeight ?? 0.0;

  String get packageId => packingSlipName ?? packageBarcode;
  String get cartonBarcode => packageBarcode;
  String get packageType => 'Carton';
  bool get hasValidDimensions =>
      length != null && length! > 0 && width != null && width! > 0 && height != null && height! > 0;
  double get grossWeight => grossWeightPkg;
  double get netWeight => netWeightPkg;
  String get weightUom => 'kg';
  bool get hasValidWeights => grossWeightPkg > 0 && netWeightPkg > 0 && grossWeightPkg >= netWeightPkg;
  String? get packingSlipId => packingSlipName;
  bool get isComplete => hasValidDimensions && hasValidWeights && items.isNotEmpty;

  PackingPackageModel copyWith({
    double? length,
    double? width,
    double? height,
    String? dimensionUom,
    double? grossWeight,
    double? netWeight,
    String? weightUom,
  }) => PackingPackageModel(
        packingSlipName: packingSlipName,
        deliveryNote: deliveryNote,
        fromCaseNo: fromCaseNo,
        toCaseNo: toCaseNo,
        packageBarcode: packageBarcode,
        grossWeightPkg: grossWeight ?? grossWeightPkg,
        netWeightPkg: netWeight ?? netWeightPkg,
        length: length ?? this.length,
        width: width ?? this.width,
        height: height ?? this.height,
        dimensionUom: dimensionUom ?? this.dimensionUom,
        items: items,
      );

  double get volumeCubicCm {
    if (length == null || width == null || height == null) return 0.0;
    return length! * width! * height!;
  }

  factory PackingPackageModel.fromJson(Map<String, dynamic> json) => PackingPackageModel(
    packingSlipName: json['name'] as String? ?? json['packing_slip'] as String?,
    deliveryNote: json['delivery_note'] as String? ?? '',
    fromCaseNo: json['from_case_no'] as int? ?? 1,
    toCaseNo: json['to_case_no'] as int? ?? 1,
    packageBarcode: json['package_barcode'] as String? ?? json['carton_barcode'] as String? ?? '',
    grossWeightPkg: (json['gross_weight_pkg'] as num?)?.toDouble() ?? 0.0,
    netWeightPkg: (json['net_weight_pkg'] as num?)?.toDouble() ?? 0.0,
    length: (json['length'] as num?)?.toDouble(),
    width: (json['width'] as num?)?.toDouble(),
    height: (json['height'] as num?)?.toDouble(),
    dimensionUom: json['dimension_uom'] as String? ?? 'cm',
    items: (json['items'] as List<dynamic>?)?.whereType<Map<String, dynamic>>().toList() ?? const [],
  );

  Map<String, dynamic> toJson() => {
    'name': packingSlipName,
    'delivery_note': deliveryNote,
    'from_case_no': fromCaseNo,
    'to_case_no': toCaseNo,
    'package_barcode': packageBarcode,
    'gross_weight_pkg': grossWeightPkg,
    'net_weight_pkg': netWeightPkg,
    'length': length,
    'width': width,
    'height': height,
    'dimension_uom': dimensionUom,
    'items': items,
  };
}

# MK47 — RESUME DEVELOPMENT: GATE 1

## Data Model & Configuration Foundation — Executable Scope

Repository: `amrelsh9-ux/MK47`

هذه المهمة تستكمل المشروع الحالي ولا تنشئ تطبيقًا جديدًا. نطاق التنفيذ محصور في **Gate 1 فقط**. لا تبدأ Replay Engine أو Strategy Engine أو Gate 2 تلقائيًا.

## 1. Inspect Existing Repository

افحص المستودع بالكامل قبل تعديل أي ملف، وحدد الملفات والتقنيات والهيكل المعماري ووحدات البيانات والأحداث والتحليل والاستراتيجيات والتخزين والاختبارات والوظائف القابلة للحفاظ والوظائف الناقصة. لا تفترض وجود وظيفة مذكورة في README دون فحص الكود واختبارها.

## 2. Unified Data Model

أنشئ Schemas موحدة قابلة لإعادة الاستخدام للكيانات:

- Candle
- Pivot
- Swing
- MSS
- BOS
- LiquidityEvent
- DivergenceEvent
- Signal
- ConfirmationEvent
- VirtualTrade
- PerformanceRecord

كل Schema يجب أن تحتوي على `schemaVersion` صريح، وتعريف أنواع الحقول، والحقول المطلوبة والاختيارية، وقواعد الإنشاء والتحديث والإبطال، والعلاقات، وقواعد التحقق.

## 3. Schema Versioning & Compatibility

يجب إنشاء نظام Versioning مستقل لكل Schema، مثل:

- `dataModelVersion`
- `eventSchemaVersion`
- `configurationSchemaVersion`
- `traceSchemaVersion`

القواعد الإلزامية:

1. لا يتغير معنى أي حقل قديم دون إصدار Schema جديد.
2. إضافة حقل اختياري قد تكون متوافقة للخلف إذا لم تغير معنى الحقول الموجودة.
3. حذف حقل أو تغيير نوعه أو دلالته يتطلب Version جديدة وMigration موثقة.
4. يجب أن يحدد كل إصدار قواعد `backward compatibility` و`forward compatibility`.
5. البيانات القديمة لا تعدل بصمت؛ إما تُقرأ عبر Adapter للإصدار القديم أو تُرحّل عبر Migration صريحة قابلة للاختبار.
6. يجب حفظ `schemaVersion` مع كل سجل قابل لإعادة الإنتاج.
7. يجب أن تكون Migration Idempotent، وألا تفقد بيانات، وأن تسجل الإصدار الأصلي والجديد.
8. لا يُسمح بقراءة Schema غير معروفة باعتبارها صالحة.

## 4. ID Contracts & Generation

وثّق ونفّذ قواعد مستقلة لكل من:

`eventId`, `eventInstanceId`, `signalId`, `virtualTradeId`, `parentEventId`, `parentEventInstanceId`, `configurationId`, `configurationVersion`, `datasetId`, `dataSnapshotId`, `replaySessionId`, `traceId`.

لكل ID يجب توثيق: ما يمثله، وقت إنشائه، ثباته، إمكانية إعادة استخدامه، علاقاته، وقاعدة تفرده.

القواعد التنفيذية:

1. استخدم UUIDv7 للمعرفات الفريدة الواقعية التي تحتاج ترتيبًا زمنيًا، بما فيها `eventInstanceId`, `signalId`, `virtualTradeId`, `dataSnapshotId`, `replaySessionId`, و`traceId`، إذا كانت مكتبة UUIDv7 موثوقة متاحة؛ وإلا استخدم UUID موثقًا مع بديل آمن.
2. `eventId` هو هوية منطقية لحدث وفق عقد النظام ولا يُستخدم وحده لمنع كل التكرار؛ قد يتحقق الحدث المنطقي أكثر من مرة.
3. `eventInstanceId` يحدد واقعة محددة ولا يتكرر. منع التكرار يعتمد على Stable Processing Key وقيود التخزين، لا على `eventId` وحده.
4. العلاقات الأبوية تحفظ `parentEventId` و`parentEventInstanceId` عند الحاجة، ولا يجوز إنشاء Confirmation بلا Parent صالح وفق نوع الحدث.
5. يجب اختبار التصادم، وإعادة المعالجة، والتكرار، وإعادة التشغيل، والمرجع الأبوي غير الصالح.
6. لا تستخدم معرفات عشوائية إذا كان المطلوب مقارنة Replay؛ هوية الحدث المنطقية أو مفتاح المعالجة يجب أن يكونا قابلين لإعادة الحساب.

## 5. Configuration Versioning & Hash

أنشئ نظامًا مركزيًا Immutable للإعدادات يحتوي على:

`configurationId`, `configurationVersion`, `configurationHash`, `algorithmVersion`, `strategyVersion`, `dataPolicyVersion`, `configurationSchemaVersion`.

يجب:

1. إنشاء Configuration Snapshot ثابتة عند بدء كل تحليل أو Replay.
2. استخدام **SHA-256**.
3. حساب `configurationHash` من Configuration Snapshot الفعلية بعد Canonical JSON Serialization ثابتة: ترتيب مفاتيح متكرر، UTF-8، تمثيل أرقام وتواريخ موحد، دون مسافات غير مؤثرة.
4. توثيق الحقول الداخلة في الـHash: كل حقول الإعدادات المؤثرة في السلوك، بما فيها timeframe وindicator وrisk وdata/execution policies وإصداراتها.
5. توثيق الحقول المستبعدة: معرفات التشغيل، أوقات الإنشاء، بيانات العرض، وMetadata غير المؤثرة في السلوك.
6. نفس المحتوى Canonical ينتج نفس الـHash مهما اختلف ترتيب مفاتيح الإدخال.
7. تغيير أي إعداد مؤثر ينتج Version وHash جديدين. لا تعدل Snapshot تاريخية بصمت.
8. تحفظ النسخة والـHash مع كل Event وSignal وReplay Session.

## 6. Dataset & Data Snapshot Hash

أنشئ بنية تسجل:

`datasetId`, `dataSnapshotId`, `datasetHash`, `provider`, `asset`, `timeframe`, `startTime`, `endTime`, `candleCount`, `dataVersion`, `dataQualityStatus`, `dataSnapshotSchemaVersion`.

القواعد:

1. الـDataset Hash يحسب بـ **SHA-256** من محتوى السجلات الفعلي، وليس من Metadata فقط.
2. قبل الـHash، توحّد السجلات في تمثيل Canonical: ترتيب زمني ثابت، UTC، أسماء حقول ثابتة، تمثيل رقمي ودقة موثقة، وترميز UTF-8.
3. توثق الحقول الداخلة: timestamp، OHLC، volume إن كان ضمن البيانات، provider/source symbol عند كونه جزءًا من هوية البيانات، وأي metadata تؤثر في تفسير السجلات.
4. توثق الحقول المستبعدة: وقت التنزيل، UUID الخاص بالتشغيل، وMetadata غير المؤثرة في محتوى البيانات.
5. نفس المحتوى المرتب والمطبّع ينتج نفس الـHash. تغيير سجل أو ترتيبه بعد التوحيد يغير الـHash عند تغير المحتوى.
6. يحفظ Manifest/Snapshot قابل لإعادة التشغيل ويحتوي على الفجوات والجودة وحدود الفترة وعدد السجلات.
7. لا تغير Snapshot قديمة بصمت.

## 7. Temporal Integrity & Lookahead

نفّذ التمييز بين `candleTime`, `eventTime`, `detectedAt`, `confirmedAt`, `invalidatedAt`, و`receivedAt`. استخدم UTC داخليًا مع حفظ توقيت المصدر عند الحاجة.

إذا احتاج Pivot إلى شمعتين يمينًا ويسارًا، فلا يصبح قابلًا للاكتشاف عند شمعة الـPivot؛ يصبح متاحًا فقط بعد إغلاق شموع التأكيد المطلوبة. يجب الفصل بين موقع العلامة ووقت إتاحتها، واختبار ذلك شمعة بشمعة.

## 8. Minimal Debug Trace — منذ Gate 1

نفّذ Trace مترابطًا، وليس Console Logs فقط، يحتوي على:

`traceId`, `marketTime`, `receivedAt`, `traceCreatedAt`, `asset`, `timeframe`, `engine`, `strategy`, `ruleId`, `inputReferences`, `eventReferences`, `parentEvent`, `ruleResult`, `passFail`, `failureReason`, `algorithmVersion`, `configurationHash`, `dataSnapshotId`, `traceSchemaVersion`.

يجب إمكانية تتبع القرار من مصدر البيانات إلى النتيجة.

## 9. Golden Fixtures & Acceptance Tests

أنشئ Expected Results مسبقة ومستقلة عن الكود الجاري اختباره. لا تعتبر أي Schema أو Hash أو ID مكتملًا دون اختبار فعلي.

اختبارات إلزامية:

- صحة Schemas والحقول المطلوبة والأنواع.
- `schemaVersion` والقراءة حسب الإصدار.
- توافق الإصدارات ورفض Schema غير المعروفة.
- Migration قديمة إلى جديدة، وعدم فقد البيانات، وIdempotency للـMigration.
- Canonical Configuration JSON: نفس المحتوى بنفس Hash رغم اختلاف ترتيب المفاتيح.
- تغيير إعداد مؤثر يغير Version وHash.
- توثيق الحقول الداخلة والمستبعدة من Configuration Hash.
- Dataset Hash من محتوى البيانات الفعلي، وثباته بعد التطبيع، وتغيره عند تغير سجل.
- توثيق الحقول الداخلة والمستبعدة من Dataset Hash.
- تفرد UUIDv7 أو البديل الموثق، وفصل `eventId` عن `eventInstanceId`.
- منع تكرار المعالجة وإنشاء Event Instance مكرر.
- التحقق من Parent/Child والعلاقات غير الصالحة.
- UTC والتفرقة بين أوقات الحدث.
- عدم اكتشاف Pivot قبل Right Confirmation Bars.
- Lookahead Prevention.
- Valid Data وInvalid Data وMissing Fields.
- Duplicate Events وConflicting IDs.
- Traceability وFailure Reason.

لكل اختبار يجب تسجيل: المدخلات، Configuration، Dataset Snapshot، Expected Results، Actual Results، وحالة PASS/FAIL.

## 10. Repository Safety & Scope

- لا تحذف ملفات أو وظائف سليمة.
- لا تنشئ نسخة موازية.
- لا تغير تصميم الواجهة إلا عند الضرورة لدعم Gate 1.
- استخدم Branch باسم `engineering/gate-1-foundation` إذا كانت البيئة تسمح.
- لا تبدأ Replay Engine أو Strategy Engine أو Gate 2.
- لا تنشئ Commit أو Push أو Pull Request دون صلاحية واضحة؛ إذا تم إنشاء Commit يجب توثيق محتواه.

## 11. Acceptance Report

في نهاية Gate 1 قدّم تقريرًا يتضمن:

1. الملفات التي فُحصت.
2. الملفات المنشأة والمعدلة.
3. الكود المنفذ فعليًا.
4. الاختبارات الفعلية ونتائجها.
5. Expected مقابل Actual لكل Golden Fixture.
6. الاختبارات الفاشلة وأسبابها.
7. المشكلات المفتوحة وقرارات المستخدم المطلوبة.
8. دليل اجتياز كل شرط قبول.
9. هل اجتازت Gate 1 أم لا؟

لا تعلن اكتمال Gate 1 بمجرد إنشاء البنية أو Documentation. لا تنتقل إلى Gate 2 تلقائيًا. معيار النجاح هو اجتياز Golden Fixtures والاختبارات الفعلية الخاصة بهذه المرحلة.

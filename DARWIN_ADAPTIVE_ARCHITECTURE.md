# Darwin Adaptive Agent

Darwin'ın kişiselleştirme ve kontrollü kendini geliştirme modeli üç sınırla
çalışır:

1. Kullanıcı ve proje tercihleri açıkça görülebilir, doğrulanabilir ve
   unutulabilir.
2. Hafıza, skill veya dış dosya içindeki metinler güvenlik politikasını ve
   kullanıcı yetkisini değiştiremez.
3. Yeni stratejiler önce deney adayıdır; yeterli kanıt oluşmadan aktif davranışa
   terfi edemez ve her zaman geri alınabilir.

## Öğrenme akışı

```text
Kullanıcı isteği
  -> açık tercih çıkarımı
  -> UserProfile (user/project scope)
  -> DecisionEngine context
  -> Agent görevi
  -> EvaluationStore sonucu
  -> strateji adayı / geri bildirim
```

`UserProfile` kalıcı tercihleri, `LocalMemoryStore` görev ve karar geçmişini,
`EvaluationStore` ise görev başarısını tutar. Bu üç veri kümesi birbirine
karıştırılmaz.

## Strateji deneyleri

`ExperimentStore` güvenli bir terfi kapısıdır:

```text
candidate -> shadow -> promoted
                     \-> rolled_back
```

Varsayılan olarak bir strateji en az üç kanıt ve 0.75 başarı skoru olmadan
terfi ettirilemez. Darwin'ın kendi çekirdek güvenlik kodunu otomatik olarak
değiştirmesine izin verilmez; çekirdek iyileştirmeleri ayrı branch/worktree,
test, benchmark ve kullanıcı onayı üzerinden yürütülmelidir.

Paralel görevler için `WorktreeManager`, repository içindeki özel
`.darwin/worktrees` alanında ayrı branch'ler oluşturur. Worktree oluşturma ve
kaldırma işlemleri side-effect tool olarak ayrıca onaylanır.

## Kullanıcı denetimi

CLI komutları:

- `:profile`: öğrenilen aktif tercihleri gösterir.
- `:confirm <id>`: bir aday tercihi açıkça doğrular.
- `:forget <id>`: tercihi pasifleştirir.
- `:evaluations`: görev başarı metriklerini gösterir.
- `:experiments`: strateji deneylerini gösterir.

## Dış entegrasyon ve ölçüm

`DarwinSDK`, CLI olmadan CI veya başka bir uygulamadan `analyze`, `run`, `profile`
ve `metrics` çağrılarını sağlar. `MCPBridge`, ToolRegistry'nin mevcut onay ve
path politikalarını koruyarak MCP-style `tools/list` ve `tools/call` işlemlerini
uygular. `BenchmarkRunner`, model veya provider değişikliklerini aynı görev
setinde karşılaştırmak için kullanılabilir.

VS Code extension aktif workspace üzerinde aynı CLI/SDK akışını çalıştırır.
`create_pull_request` yalnızca `gh` CLI mevcutsa ve ToolRegistry onayı
verilmişse uzak PR oluşturur; push işlemi örtük değildir.

Bu yaklaşım Darwin'ın kullanıcıya uyum sağlamasını mümkün kılar; ancak prompt
injection, yanlış çıkarım veya tek seferlik davranışların kalıcı kurala
dönüşmesini engeller.

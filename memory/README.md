# Darwin Memory Store

Bu klasör Darwin'ın yerel hafıza deposudur. Ana kaynak `memory.db` SQLite
veritabanıdır; kategori klasörleri eski JSONL kayıtları ve migration/archive
namespace'i olarak korunur. Agent yalnızca kapsamı, güveni ve context bütçesi
uygun kayıtları geri çağırır.

## Kategoriler

- `projects/`: Proje ve mimari bilgileri
- `user/`: Kullanıcı tercihleri ve kişilik bilgileri
- `conversations/`: Sohbet oturumu kayıtları ve özetleri
- `decisions/`: Darwin'ın verdiği kararlar
- `strategies/`: Başarılı/başarısız görev stratejileri
- `system/`: Sistem metadata'sı ve tool katalog kayıtları

Hafıza kökü ve kategori klasörleri Unix'te `0700`, kayıt dosyaları `0600`
izinleriyle tutulur. Hafıza dosyaları yerel kalır. Bu klasördeki gerçek kayıtlar
Git'e eklenmez.
Kayıtlar TencentDB-Agent-Memory'deki L0-L3 ayrımından esinlenen yerel
katmanlarla tutulur: ham sohbet L0, Darwin'ın modelsiz çıkardığı atomlar L1,
proje/karar kayıtları L2, kullanıcı ve uzun vadeli strateji kayıtları L3'tür.
Agent L1-L3 katmanlarından sınırlı lexical bağlam geri çağırır; L0 audit
kayıtları varsayılan model context'ine girmez. Pending proposal'lar kullanıcı
onayı olmadan aktif memory'ye dönüşmez. Uzak veritabanı kullanılmaz; isteğe
bağlı lokal embedding kurulamazsa lexical fallback çalışır.
Proposal, audit, version, forget/restore ve migration işlemleri SQLite içinde
izlenebilir. Hafıza içeriği yalnızca referanstır; tool, izin veya system prompt
yetkisi vermez. `:memory-export` ve `:memory-import` ile yedekleme yapılabilir;
şifreli export için `memory-crypto` extra ve kullanıcı anahtarı gerekir.
SQLite kasasını şifrelemek için SQLCipher backend'i ve
`DARWIN_MEMORY_ENCRYPTION_KEY` gerekir; backend yoksa Darwin plaintext'e
geçiş yapmadan başlatmayı reddeder.
Kullanıcı geri bildirimi kaydedilirken ilgili kararın görev türü, araçları ve
risk seviyesi de yerel kayda eklenir; sonraki kararlar bu sinyali modelsiz
olarak kullanır.

# Darwin Memory Store

Bu klasör Darwin'ın yerel hafıza deposudur. Klasör yapısı ilk çalıştırmada
oluşturulur; agent loop yalnızca kararın seçtiği kategorilerden sınırlı ve
deterministik bağlam geri çağırır.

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
Agent yalnızca kararın seçtiği kategorilerden deterministik anahtar kelime
eşleşmesiyle sınırlı bağlam geri çağırır; uzak veritabanı, embedding servisi
ve LLM tabanlı hafıza düzenleyicisi kullanılmaz.
Kullanıcı geri bildirimi kaydedilirken ilgili kararın görev türü, araçları ve
risk seviyesi de yerel kayda eklenir; sonraki kararlar bu sinyali modelsiz
olarak kullanır.

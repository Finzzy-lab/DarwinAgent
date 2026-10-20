# CoderFin

> Local çalışan, çok dilli ve kişiselleştirilebilir bir coder AI asistanı.

## CoderFin Nedir?

CoderFin, hazır bir **coder dil modeli** temel alınarak oluşturulacak kişisel bir AI asistanıdır. Amaç yeni bir yapay zekâ modeli eğitmek veya model ağırlıklarını değiştirmek değil; mevcut bir modeli **system prompt, davranış kuralları, hafıza ve proje bağlamı** ile CoderFin'e dönüştürmektir.

CoderFin'in temel amacı yalnızca kod üretmek değildir. Kullanıcının projelerini anlayan, geçmiş kararları ve tercihleri hatırlayan, proje bağlamını koruyan ve zaman içinde kullanıcıyı tanıyan bir yazılım geliştirme yardımcısı olmasıdır.

## Temel Hedefler

- Local ve mümkün olduğunca offline çalışmak
- Birden fazla programlama dilinde güçlü olmak
- Projelerin tamamını bağlam içinde anlayabilmek
- Proje bazlı kalıcı hafıza kullanmak
- Kullanıcıya ait kişilik/tercih hafızası kullanmak
- Geçmiş kararları ve proje gelişimini hatırlayabilmek
- Kod üretmenin yanında analiz, hata ayıklama, refactor ve mimari konusunda yardımcı olmak
- Kullanıcının seviyesine ve çalışma tarzına göre cevap verebilmek
- Modelden bağımsız bir CoderFin davranış katmanı oluşturmak

## Desteklenmesi Gereken Teknolojiler

CoderFin yalnızca Java için tasarlanmayacaktır.

Öncelikli alanlar:

- **Python**
- **C++**
- **C#**
- **Java**
- **Rust**
- **Kotlin**
- **Swift**
- **Unity Engine**

### Unity Engine

Unity desteği CoderFin için kritik bir gereksinimdir.

CoderFin'in yalnızca C# syntax'ını bilmesi yeterli değildir. Unity'nin çalışma mantığını, component tabanlı yapısını, `MonoBehaviour`, scene/object ilişkilerini, lifecycle'ı, ScriptableObject'leri, editor tarafını ve yaygın Unity mimarilerini anlayabilmesi hedeflenmektedir.

## Hafıza Sistemi

CoderFin'de iki ana hafıza bulunacaktır.

### 1. Proje Bazlı Hafıza

Her proje kendi bağlamına sahip olacaktır.

CoderFin bir komutla projeyi analiz ederek proje için özel bir hafıza/özet dosyası oluşturabilecektir.

Bu hafızada örneğin:

- Projenin adı
- Kullanılan diller
- Framework ve engine'ler
- Proje türü
- Projenin amacı
- Proje mimarisi
- Önemli sistemler
- Dosya/klasör yapısının özeti
- Kullanılan kütüphaneler
- Önemli teknik kararlar
- Bilinen problemler
- Teknik borçlar
- Geliştirici seviyesi
- Proje geliştirme sürecindeki önemli değişiklikler

bulunabilir.

Amaç, CoderFin'in projeye her seferinde sıfırdan bakmak yerine önce bu hafızayı okuyarak projeyi hızlıca kavramasıdır.

### 2. Kişilik Bazlı Hafıza

Bu hafıza projelerden bağımsızdır.

CoderFin burada kullanıcıyla ilgili zaman içinde öğrenilen ve tekrar kullanılabilecek bilgileri tutabilir.

Örneğin:

- Kullanıcının kodlama seviyeleri
- Tercih ettiği açıklama biçimi
- Kodlama alışkanlıkları
- Tasarım/architecture tercihleri
- Sık kullandığı teknolojiler
- Öğrenmekte olduğu konular
- Daha önce alınmış genel kararlar
- Kullanıcının çalışma tarzı

Buradaki amaç her konuşmayı kaydetmek değildir.

Sistem, konuşmalardan **önemli ve uzun vadede yararlı bilgileri çıkarmayı** hedefler.

## Hafızanın Çalışma Mantığı

CoderFin'in hafızası basit bir sohbet geçmişi olmayacaktır.

Temel mantık:

```text
Konuşma
   ↓
Önemli bilgi / karar / tercih çıkarımı
   ↓
Hafızaya kaydetme
   ↓
Gelecekte ilgili olduğunda geri çağırma
   ↓
Modelin bağlamına ekleme
```

Yani modelin ağırlıklarının içine yeni bilgiler yazılmayacaktır.

Model sabit kalırken, CoderFin'in dışındaki hafıza sistemi zamanla büyüyecektir.

## Proje Analizi

CoderFin'in önemli özelliklerinden biri proje tarama mekanizmasıdır.

Kullanıcı CoderFin'e bir proje analiz komutu verdiğinde sistem:

1. Proje dosyalarını inceler.
2. Kullanılan dilleri tespit eder.
3. Framework/engine ve bağımlılıkları belirler.
4. Projenin yapısını analiz eder.
5. Önemli dosya ve sistemleri belirler.
6. Projenin amacını anlamaya çalışır.
7. Geliştiricinin proje üzerindeki seviyesine dair bir değerlendirme oluşturabilir.
8. Önemli teknik kararları ve kuralları çıkarır.
9. Projeye özel hafıza dosyasını oluşturur veya günceller.

Bu dosya daha sonra CoderFin'in proje bağlamını hızlı şekilde yüklemesini sağlar.

## Kişilik ve Davranış

CoderFin'in kişiliği modelin kendisinden bağımsız tasarlanacaktır.

Davranış katmanı ile:

- Konuşma tarzı
- Açıklama seviyesi
- Kod üretme biçimi
- Eleştirme ve öneri biçimi
- Kullanıcıya yaklaşımı
- Teknik karar alma yaklaşımı
- Proje kurallarına uyma davranışı

belirlenebilir.

Kişilik hafızası ise CoderFin'in zaman içerisinde kullanıcı hakkında çıkardığı kalıcı bilgileri destekler.

## Model Yaklaşımı

CoderFin sıfırdan eğitilmiş bir model olmayacaktır.

Plan:

```text
Hazır coder modeli
        +
System Prompt
        +
CoderFin kişiliği
        +
Kişilik hafızası
        +
Proje hafızası
        +
Güncel proje bağlamı
        =
CoderFin
```

Model ağırlıklarını değiştirmek veya fine-tune etmek başlangıç hedefi değildir.

Bu nedenle CoderFin'in davranış katmanı, mümkün olduğunca modelden bağımsız tasarlanacaktır. İleride temel model değişse bile CoderFin'in kişilik ve hafıza sistemi korunabilmelidir.

## Donanım Hedefi

İlk sistem, aşağıdaki donanım göz önünde bulundurularak tasarlanacaktır:

- **CPU:** AMD Ryzen 3 3100
- **GPU:** AMD Radeon RX 5500 XT
- **RAM:** 16 GB

Bu nedenle model seçimi yapılırken yalnızca benchmark performansı değil, local kullanım için gereken RAM/VRAM ve hız da dikkate alınacaktır.

## İlk Aşama

İlk aşamada amaç CoderFin'i komple bir uygulama haline getirmek değildir.

Öncelik:

1. Uygun coder modelini seçmek.
2. Modeli local olarak çalıştırmak.
3. Modelin davranışını system prompt ile CoderFin'e göre şekillendirmek.
4. Kişilik hafızası konseptini oluşturmak.
5. Proje hafızası formatını oluşturmak.
6. Proje analizinden hafıza oluşturma mantığını tasarlamak.
7. Hafızanın modele nasıl aktarılacağını belirlemek.

## Uzun Vadeli Vizyon

CoderFin'in hedefi basit bir "kod yazan chatbot" olmak değildir.

Hedeflenen deneyim:

> Kullanıcının projelerini bilen, geçmiş teknik kararları hatırlayan, kullanıcının çalışma tarzını zaman içinde öğrenen ve gerektiğinde bu bilgileri kullanarak yazılım geliştirme sürecine eşlik eden kişisel bir coder AI.

CoderFin'in temel felsefesi:

**Her şeyi hatırlamak yerine, önemli olanı öğrenmek ve gerektiğinde doğru bilgiyi hatırlamak.**

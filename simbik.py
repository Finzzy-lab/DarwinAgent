#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Şimbik Hesap Makinesi 🧮
Şimbik projesi kapsamında terminal üzerinde çalışan neşeli ve pratik bir hesap makinesi.
"""


def simbik_banner():
    print("=" * 42)
    print("       🎉 ŞİMBİK HESAP MAKİNESİNE HOŞ GELDİNİZ! 🎉")
    print("=" * 42)
    print("  Neşeli, pratik ve hızlı işlem yardımcınız.")
    print("-" * 42)


def topla(a, b):
    return a + b


def cikar(a, b):
    return a - b


def carp(a, b):
    return a * b


def bol(a, b):
    if b == 0:
        return "Hata: Sıfıra bölme yapılamaz!"
    return a / b


def us_al(a, b):
    return a ** b


def main():
    simbik_banner()

    while True:
        print("\nİşlem Seçenekleri:")
        print("  1. Toplama (+)")
        print("  2. Çıkarma (-)")
        print("  3. Çarpma (*)")
        print("  4. Bölme (/)")
        print("  5. Üs Alma (^)")
        print("  6. Çıkış")

        secim = input("\nŞimbik soruyor: Hangi işlemi yapmak istersin? (1-6): ").strip()

        if secim == "6":
            print("\nŞimbik diyor ki: Görüşürüz! Yine beklerim! 👋")
            break

        if secim in ("1", "2", "3", "4", "5"):
            try:
                sayi1 = float(input("Birinci sayıyı gir bakalım: "))
                sayi2 = float(input("İkinci sayıyı gir bakalım: "))
            except ValueError:
                print("\n⚠️ Eyvah! Geçersiz bir sayı girdin. Lütfen tekrar dene.")
                continue

            if secim == "1":
                sonuc = topla(sayi1, sayi2)
                islem_adi = "Toplama"
            elif secim == "2":
                sonuc = cikar(sayi1, sayi2)
                islem_adi = "Çıkarma"
            elif secim == "3":
                sonuc = carp(sayi1, sayi2)
                islem_adi = "Çarpma"
            elif secim == "4":
                sonuc = bol(sayi1, sayi2)
                islem_adi = "Bölme"
            else:
                sonuc = us_al(sayi1, sayi2)
                islem_adi = "Üs Alma"

            print(f"\n✨ [{islem_adi}] Sonucu: {sonuc}")
        else:
            print("\n⚠️ Şimbik anlamadı: 1 ile 6 arasında geçerli bir seçenek seçmelisin!")


if __name__ == "__main__":
    main()

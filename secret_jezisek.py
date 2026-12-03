#!/usr/bin/env python3
"""Losování Secret Ježíška.

Každý dostane právě jednoho člověka, nikdo nedostane sám sebe
a každý bude mít právě jednoho Ježíška.
"""
import os
import random

KOLEGOVE = [
    "Vojta", "Tomáš", "Ondra M.", "Ondra P.", "Lucie",
    "Aneta", "Pavla", "Pavel", "Michal",
]


def losuj(jmena):
    # Náhodně zamícháme a uděláme z lidí jeden kruh:
    # každý obdarovává toho, kdo je za ním (poslední prvního).
    # Tím je zaručeno, že nikdo nemá sám sebe a nikdo nemá dva Ježíšky.
    poradi = jmena[:]
    random.shuffle(poradi)
    return {poradi[i]: poradi[(i + 1) % len(poradi)] for i in range(len(poradi))}


def smaz_obrazovku():
    os.system("cls" if os.name == "nt" else "clear")


def main():
    dvojice = losuj(KOLEGOVE)
    zbyva = list(KOLEGOVE)

    while zbyva:
        smaz_obrazovku()
        print("🎄 SECRET JEŽÍŠEK 🎄\n")
        print("Ještě se nepodívali:", ", ".join(zbyva))
        jmeno = input("\nNapiš své jméno (přesně jak je výše): ").strip()
        if jmeno not in zbyva:
            input("Tohle jméno neznám, nebo už se dotyčný díval. [Enter]")
            continue
        smaz_obrazovku()
        print(f"{jmeno}, jsi Ježíšek pro:  🎁  {dvojice[jmeno]}  🎁")
        input("\nZapamatuj si to a stiskni Enter (obrazovka se smaže)...")
        zbyva.remove(jmeno)

    smaz_obrazovku()
    print("Hotovo! Všichni si vylosovali. Veselé Vánoce! 🎅")


if __name__ == "__main__":
    main()

"""Side – Testkjøp. Jurymedlemmet gjennomfører et reelt kjøp hos tildelte
butikker og logger funn steg for steg (7 steg i en tidslinje + én generell
kommentar om butikken). Bringprisen har ikke Kundeservice-steget, men har
i stedet «Sporing»: pakken fulgt fra bestilling via EDI og terminal til den
er levert. Hvert steg lagres for seg (ett skrivekall per
lagring, se sheets.write_testkjop_steg) – ikke én stor skjema-innsending.

«Kjøp» og «Levering» er to separate steg (de var en periode slått sammen
til «Kjøp og levering» – gamle rader fordeles automatisk, se
jury.normaliser_testkjop_steg). Oppsummeringen nederst er en sjekkliste
over HELE testkjøpet: hvert steg med sine underpunkter, krysset av etter
hvert som de fylles ut.

Helt til slutt gir jurymedlemmet et TERNINGKAST (1–6) for hele testkjøpet,
med en kort begrunnelse. Det åpnes først når «Pengene tilbake» er lagret,
lagres som en egen rad (Steg = «Terningkast», terningkastet i Score-
kolonnen, begrunnelsen i Kommentar) og telles IKKE med i stegenes snitt
(annen skala: 1–6 mot 1–5). Det påvirker heller ikke Bring-kriteriene i
Del 2, som leses fra egne kriteriekolonner.

Alt lagres per (butikk, jurymedlem), så to jurymedlemmer kan testkjøpe hos
samme butikk uten å overskrive hverandre – de får hver sin egen tidslinje."""

from datetime import datetime as _datetime
from html import escape as _escape

import streamlit as st

from components import kopier_knapp, topptekst, tom_tilstand, vis_feil
from data import naa_norsk
from jury import (
    beregn_dager_til_refusjon, beregn_leveringsavvik, beregn_testkjop_status, normaliser_testkjop_steg, read_criteria,
    read_jury, testkjop_trenger_opprydding,
)
from pptx_eksport import bygg_testkjop_slide
from sheets import (
    TESTKJOP_KRITERIER, TESTKJOP_TIDSLINJE_STEG, read_stores, read_testkjop, read_testkjop_tildeling,
    skriv_oppdelte_testkjop_steg, write_testkjop_steg,
)

topptekst("Testkjøp")

sh = st.session_state.get("_sh")
if not sh:
    st.warning("Google Sheets-tilkoblingen mangler – gå til **Innstillinger**.", icon=":material/cloud_off:")
    st.stop()

try:
    jury = read_jury(sh)
    butikker, _ = read_stores(sh)
    tildeling = read_testkjop_tildeling(sh)
    testkjop_data = read_testkjop(sh)
    kriterier_info = {k["kriterium"]: k for k in read_criteria(sh)}
except Exception as e:
    vis_feil("Kunne ikke lese testkjøp-data", e)
    st.stop()

navn_liste_jury = sorted(jury.keys())
if not navn_liste_jury:
    st.info("Ingen jurymedlemmer er lagt til ennå – gjør det under **Innstillinger → Jury og kriterier**.", icon=":material/info:")
    st.stop()

jurynavn = st.selectbox("Ditt navn (jurymedlem)", navn_liste_jury, key="_tk_jurynavn")
mine_butikker = sorted(tildeling.get(jurynavn, set()))

if not mine_butikker:
    tom_tilstand("🛍️", "Ingen testkjøp-butikker tildelt deg ennå", "Ta kontakt med juryleder for å bli tildelt butikker under Innstillinger.")
    st.stop()

STATUS_FARGE_TK = {
    "Ikke startet": "#8A8780", "Bestilt": "#4472C4", "Venter på levering": "#C8A200", "Levert": "#5B9BD5",
    "Retur sendt": "#ED7D31", "Venter på refusjon": "#C8A200", "Ferdig": "#1E8E5A",
}


def _status_badge(status):
    farge = STATUS_FARGE_TK.get(status, "#888")
    st.markdown(
        f'<span class="status-merkelapp" style="background:color-mix(in srgb, {farge} 12%, transparent);color:{farge};">{status}</span>',
        unsafe_allow_html=True,
    )


# ─────────────────────────────────────────────
# Listevisning
# ─────────────────────────────────────────────
if not st.session_state.get("_tk_apnet_butikk"):
    st.subheader("Dine testkjøp-butikker", anchor=False)
    for butikk in mine_butikker:
        steg_for_butikk = testkjop_data.get((butikk, jurynavn), {})
        status = beregn_testkjop_status(steg_for_butikk)
        with st.container(border=True):
            rc1, rc2, rc3 = st.columns([3, 2, 1])
            with rc1:
                st.markdown(f"**{butikk}**")
                st.caption(butikker.get(butikk, {}).get("bransje", ""))
            with rc2:
                _status_badge(status)
            with rc3:
                if st.button("Åpne →", key=f"apne_tk_{butikk}", use_container_width=True):
                    st.session_state["_tk_apnet_butikk"] = butikk
                    st.rerun()
    st.stop()


# ─────────────────────────────────────────────
# Detaljvisning for én butikk
# ─────────────────────────────────────────────
apnet_butikk = st.session_state["_tk_apnet_butikk"]
if st.button("← Alle mine testkjøp-butikker"):
    st.session_state["_tk_apnet_butikk"] = None
    st.session_state["_tk_apent_steg"] = None
    st.rerun()

_lagrede_steg = testkjop_data.get((apnet_butikk, jurynavn), {})
alle_steg = normaliser_testkjop_steg(_lagrede_steg)
status = beregn_testkjop_status(alle_steg)

dc1, dc2 = st.columns([4, 1])
with dc1:
    st.markdown(f"## {apnet_butikk}")
    if butikker.get(apnet_butikk, {}).get("url"):
        st.link_button("Besøk butikk", butikker[apnet_butikk]["url"], icon=":material/open_in_new:")
with dc2:
    _status_badge(status)

st.write("")

# ── Generell kommentar til nettbutikken (ikke knyttet til ett spesifikt steg) ──
_generell_eksisterende = alle_steg.get("Generell kommentar", {}).get("Kommentar", "")
generell_kommentar = st.text_area(
    "Generell kommentar til nettbutikken",
    value=_generell_eksisterende,
    placeholder="F.eks. generelt inntrykk, produktside, søk, osv.",
    key=f"tk_{apnet_butikk}_{jurynavn}_generell_kommentar",
)
if st.button("Lagre kommentar", icon=":material/save:", key=f"tk_{apnet_butikk}_{jurynavn}_generell_kommentar_lagre"):
    try:
        write_testkjop_steg(sh, apnet_butikk, jurynavn, "Generell kommentar", {"Kommentar": generell_kommentar})
    except Exception as e:
        vis_feil("Kunne ikke lagre kommentaren", e)
    else:
        st.toast("Lagret", icon=":material/check_circle:")
        st.rerun()

st.divider()

TIDSLINJE_STEG = TESTKJOP_TIDSLINJE_STEG

# ── Tidslinje: klikkbare steg, radvis (ny kolonnerad per 4 – holder rekkefølgen riktig når kolonnene stables på mobil) ──
for rad_start in range(0, len(TIDSLINJE_STEG), 4):
    steg_kolonner = st.columns(4)
    for j, steg in enumerate(TIDSLINJE_STEG[rad_start:rad_start + 4]):
        i = rad_start + j
        ferdig = steg in alle_steg
        merke = f"✓ {steg}" if ferdig else f"{i + 1}. {steg}"
        with steg_kolonner[j]:
            if st.button(merke, key=f"tidslinje_{steg}", use_container_width=True, type="primary" if ferdig else "secondary"):
                st.session_state["_tk_apent_steg"] = steg
                st.rerun()
_apent_steg = st.session_state.get("_tk_apent_steg")
if _apent_steg not in TIDSLINJE_STEG:  # f.eks. «Kundeservice», som er fjernet
    _apent_steg = TIDSLINJE_STEG[0]
if _apent_steg:
    st.caption(f"Åpent steg: **{_apent_steg}**")

st.divider()

# "" = ikke valgt ennå. Før sto «1» forhåndsvalgt, slik at et steg som ble
# lagret uten at noen faktisk valgte score, fikk score 1 – det trakk ned
# snittet og gjorde at sjekklisten ikke kunne se om score var satt.
SCORE_VALG = ["", "1", "2", "3", "4", "5", "Ikke aktuelt"]


def _score_widget(key, eksisterende=""):
    idx = SCORE_VALG.index(eksisterende) if eksisterende in SCORE_VALG else 0
    return st.selectbox("Score", SCORE_VALG, index=idx, key=key, format_func=lambda v: v or "– Velg score –")


KRITERIE_VALG = ["", "1", "2", "3", "4", "5", "Ikke aktuelt"]


def _uten_nummer(kriterium):
    """«4.1 Tid fra bestilling til innlevering» → «Tid fra bestilling til
    innlevering». Nummeret er fortsatt kolonnenavnet i arket (Del 2-
    formlene), det vises bare ikke i appen."""
    foran, _, bak = kriterium.partition(" ")
    return bak if bak and foran.replace(".", "").isdigit() else kriterium


def _kriterie_widget(kriterium, key_prefix, eksisterende):
    idx = KRITERIE_VALG.index(eksisterende) if eksisterende in KRITERIE_VALG else 0
    svar = st.selectbox(_uten_nummer(kriterium), KRITERIE_VALG, index=idx, key=f"{key_prefix}_{kriterium}".replace(" ", "_"), format_func=lambda v: v or "– Velg –")
    if kriterier_info.get(kriterium, {}).get("kort"):
        st.caption(kriterier_info[kriterium]["kort"])
    return svar


def _snitt_av_kriterier(svar):
    tall = [int(v) for v in svar.values() if v.isdigit()]
    return f"{sum(tall) / len(tall):.1f}".removesuffix(".0") if tall else ""


def _tidspunkt_widgets(key_prefix, eksisterende="", label="Tidspunkt"):
    naa = naa_norsk()
    try:
        eksisterende_dt = _datetime.strptime(eksisterende, "%Y-%m-%d %H:%M") if eksisterende else naa
    except ValueError:
        eksisterende_dt = naa
    st.caption(label)
    c1, c2 = st.columns(2)
    dato = c1.date_input("Dato", value=eksisterende_dt.date(), key=f"{key_prefix}_dato", label_visibility="collapsed")
    klokkeslett = c2.time_input("Klokkeslett", value=eksisterende_dt.time(), key=f"{key_prefix}_tid", label_visibility="collapsed")
    return f"{dato.isoformat()} {klokkeslett.strftime('%H:%M')}"


def _render_felt(feltnavn, typ, label, key_prefix, eksisterende):
    key = f"{key_prefix}_{feltnavn}".replace(" ", "_")
    if typ == "ja_nei":
        valg = ["", "Ja", "Nei"]
        idx = valg.index(eksisterende) if eksisterende in valg else 0
        return st.selectbox(label, valg, index=idx, key=key, format_func=lambda v: v or "– Velg –")
    if typ == "ja_delvis_nei":
        valg = ["", "Ja", "Delvis", "Nei"]
        idx = valg.index(eksisterende) if eksisterende in valg else 0
        return st.selectbox(label, valg, index=idx, key=key, format_func=lambda v: v or "– Velg –")
    if typ == "leveringsalternativ":
        valg = ["", "Pakkeboks", "Hentested", "Postkasse", "Hjemlevering", "Annet"]
        idx = valg.index(eksisterende) if eksisterende in valg else 0
        return st.selectbox(label, valg, index=idx, key=key, format_func=lambda v: v or "– Velg –")
    if typ == "returlosning":
        valg = ["", "Ja", "Nei, kunden må ordne selv"]
        idx = valg.index(eksisterende) if eksisterende in valg else 0
        return st.selectbox(label, valg, index=idx, key=key, format_func=lambda v: v or "– Velg –")
    if typ == "number":
        try:
            default = int(eksisterende) if eksisterende else 0
        except ValueError:
            default = 0
        return str(st.number_input(label, min_value=0, value=default, step=1, key=key))
    if typ == "text":
        return st.text_input(label, value=eksisterende, key=key)
    if typ == "date":
        # Tom til den er fylt ut: datoene går til Del 2 i arket og styrer status.
        try:
            default_dato = _datetime.strptime(eksisterende, "%Y-%m-%d").date() if eksisterende else None
        except ValueError:
            default_dato = None
        valgt = st.date_input(label, value=default_dato, key=key, format="DD.MM.YYYY")
        return valgt.isoformat() if valgt else ""
    if typ == "tidspunkt_valgfri":
        try:
            verdi = _datetime.strptime(eksisterende, "%Y-%m-%d %H:%M") if eksisterende else None
        except ValueError:
            verdi = None
        st.caption(label)
        c1, c2 = st.columns(2)
        dato = c1.date_input("Dato", value=verdi.date() if verdi else None, key=f"{key}_dato", label_visibility="collapsed", format="DD.MM.YYYY")
        tid = c2.time_input("Klokkeslett", value=verdi.time() if verdi else None, key=f"{key}_tid", label_visibility="collapsed")
        return f"{dato.isoformat()} {tid.strftime('%H:%M')}" if dato and tid else ""
    if typ == "tidspunkt":
        return _tidspunkt_widgets(key, eksisterende, label=label)
    return ""


STEG_FELT_SPEC = {
    "Kjøp": [
        ("ETA vist", "ja_nei", "ETA vist?"),
        ("Lovet leveringsdato", "date", "Lovet leveringsdato"),
        ("Måtte opprette konto", "ja_nei", "Måtte opprette konto?"),
        ("Totalpris vist", "ja_nei", "Totalpris vist før betaling?"),
    ],
    "Sporing": [
        ("Sporingsnummer", "text", "Sporingsnummer"),
        ("Forhåndsmeldt (EDI)", "tidspunkt_valgfri", "Forhåndsmeldt (EDI) – sporingen oppdatert"),
        ("Innlevert terminal", "tidspunkt_valgfri", "Ankommet terminal"),
    ],
    "Levering": [
        ("Leveringsalternativ", "leveringsalternativ", "Leveringsalternativ"),
        ("Faktisk leveringsdato", "date", "Levert (faktisk leveringsdato)"),
        ("Emballasje", "text", "Emballasje (beskrivelse)"),
        ("Produkt som beskrevet", "ja_nei", "Produkt som beskrevet?"),
        ("Returinfo i pakken", "ja_nei", "Returinfo i pakken?"),
    ],
    "Kommunikasjon": [
        ("Ordrebekreftelse mottatt", "tidspunkt", "Ordrebekreftelse mottatt"),
        ("Info om retur", "ja_nei", "Info om retur?"),
        ("Mersalg", "ja_nei", "Mersalg?"),
        ("Råd og tips", "ja_nei", "Råd og tips?"),
    ],
    "Retur": [
        ("Har returløsning", "returlosning", "Har returløsning?"),
        ("Avstand innlevering", "text", "Avstand til innleveringssted (km eller fritekst)"),
        ("Beskjed retur mottatt", "ja_nei", "Beskjed om at retur er mottatt?"),
        ("Beskjed retur tidspunkt", "tidspunkt", "Tidspunkt for beskjeden om at retur er mottatt"),
    ],
    "Pengene tilbake": [
        ("Dato refusjon", "date", "Penger tilbake (dato for refusjon)"),
        ("Fikk beskjed refusjon", "ja_nei", "Fikk beskjed om refusjon?"),
    ],
}


def _tid(tekst):
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return _datetime.strptime(str(tekst).strip(), fmt)
        except ValueError:
            pass
    return None


def _varighet(fra, til):
    """Tid mellom to tidspunkt som «2 d 4 t». Er ett av dem bare en dato
    (faktisk leveringsdato), vises hele dager."""
    a, b = _tid(fra), _tid(til)
    if not (a and b) or b < a:
        return ""
    if len(str(fra).strip()) == 10 or len(str(til).strip()) == 10:
        dager = (b.date() - a.date()).days
        return f"{dager} d"
    timer = int((b - a).total_seconds() // 3600)
    dager, timer = divmod(timer, 24)
    return f"{dager} d {timer} t" if dager else f"{timer} t"


def _norsk_tid(tekst):
    t = _tid(tekst)
    if not t:
        return "–"
    return t.strftime("%d.%m.%Y") if len(str(tekst).strip()) == 10 else t.strftime("%d.%m.%Y kl. %H:%M")


def _sporingskjede():
    """[(etikett, tidspunkt), ...] fra bestilling til levert – hentet fra
    stegene Kjøp, Sporing og Levering, så ingenting fylles inn to ganger."""
    sporing, levering = alle_steg.get("Sporing", {}), alle_steg.get("Levering", {})
    levert = "Levert" + (f" ({levering['Leveringsalternativ'].lower()})" if levering.get("Leveringsalternativ") else "")
    return [
        ("Bestilt", alle_steg.get("Kjøp", {}).get("Tidspunkt", "")),
        ("Forhåndsmeldt (EDI)", sporing.get("Forhåndsmeldt (EDI)", "")),
        ("Ankommet terminal", sporing.get("Innlevert terminal", "")),
        (levert, levering.get("Faktisk leveringsdato", "")),
    ]


def _vis_sporingskjede():
    kjede = _sporingskjede()
    deler = ['<div class="tk-sporing">']
    forrige = ""
    for i, (etikett, nar) in enumerate(kjede):
        if i:
            varighet = _varighet(forrige, nar)
            deler.append(f'<div class="tk-sporing-pil">{("→ " + varighet) if varighet else "→"}</div>')
        klasse = " ok" if nar else ""
        deler.append(
            f'<div class="tk-sporing-ledd{klasse}"><div class="tk-sporing-etikett">{_escape(etikett)}</div>'
            f'<div class="tk-sporing-tid">{_escape(_norsk_tid(nar))}</div></div>'
        )
        if nar:
            forrige = nar
    deler.append("</div>")
    st.markdown("".join(deler), unsafe_allow_html=True)
    totalt = _varighet(kjede[0][1], kjede[-1][1])
    if totalt:
        st.caption(f"Fra bestilling til levert: **{totalt}**")


def _render_generisk_steg(steg):
    eksisterende = alle_steg.get(steg, {})
    key_prefix = f"tk_{apnet_butikk}_{jurynavn}_{steg}".replace(" ", "_")

    if steg == "Levering":
        lovet = alle_steg.get("Kjøp", {}).get("Lovet leveringsdato", "")
        faktisk_na = eksisterende.get("Faktisk leveringsdato", "")
        if lovet and faktisk_na:
            avvik = beregn_leveringsavvik(lovet, faktisk_na)
            if avvik:
                st.info(avvik, icon=":material/local_shipping:")
    if steg == "Sporing":
        st.caption("Følg pakken fra bestilling til levering. Bestilt hentes fra «Kjøp», levert fra «Levering».")
        _vis_sporingskjede()
        nummer = eksisterende.get("Sporingsnummer", "").strip()
        if nummer:
            st.link_button("Åpne sporing hos Posten", f"https://sporing.posten.no/sporing/{nummer}", icon=":material/local_shipping:")
    if steg == "Pengene tilbake":
        retur_tidspunkt = alle_steg.get("Retur", {}).get("Tidspunkt", "")
        dato_refusjon_na = eksisterende.get("Dato refusjon", "")
        if retur_tidspunkt and dato_refusjon_na:
            dager = beregn_dager_til_refusjon(retur_tidspunkt, dato_refusjon_na)
            if dager is not None:
                st.info(f"{dager} dag{'er' if dager != 1 else ''} fra innlevering til refusjon.", icon=":material/payments:")

    # «Kommunikasjon», «Levering» og «Pengene tilbake» har ikke eget
    # tidspunkt – «Ordrebekreftelse mottatt» / «Faktisk leveringsdato» /
    # «Dato for refusjon» er det som er relevant der. «Retur» sitt tidspunkt har en egen, tydeligere etikett
    # siden det lett forveksles med det separate «Tidspunkt for beskjeden»-
    # feltet lenger ned (de to måler ulike ting - se STEG_FELT_SPEC).
    TIDSPUNKT_LABEL = {"Kjøp": "Bestilt", "Retur": "Retur sendt (brukes til å beregne dager til refusjon)"}
    viser_tidspunkt = steg not in ("Kommunikasjon", "Sporing", "Levering", "Pengene tilbake", "Samlet vurdering")
    tidspunkt = (
        _tidspunkt_widgets(f"{key_prefix}_tidspunkt", eksisterende.get("Tidspunkt", ""), label=TIDSPUNKT_LABEL.get(steg, "Tidspunkt"))
        if viser_tidspunkt else ""
    )
    kriterier_i_steg = TESTKJOP_KRITERIER.get(steg, [])
    kriterie_svar = {k: _kriterie_widget(k, key_prefix, eksisterende.get(k, "")) for k in kriterier_i_steg}
    score = _snitt_av_kriterier(kriterie_svar) if kriterier_i_steg else _score_widget(f"{key_prefix}_score", eksisterende.get("Score", ""))

    felter = {}
    for feltnavn, typ, label in STEG_FELT_SPEC.get(steg, []):
        felter[feltnavn] = _render_felt(feltnavn, typ, label, key_prefix, eksisterende.get(feltnavn, ""))
        if feltnavn == "Har returløsning" and felter[feltnavn] == "Nei, kunden må ordne selv":
            st.error("🚩 Rødt flagg: butikken har ingen returløsning – kunden må ordne returen selv.", icon=":material/flag:")

    kommentar = st.text_area("Kommentar", value=eksisterende.get("Kommentar", ""), key=f"{key_prefix}_kommentar")

    if st.button("Lagre steg", type="primary", icon=":material/save:", key=f"{key_prefix}_lagre"):
        if viser_tidspunkt:
            felter["Tidspunkt"] = tidspunkt
        felter["Score"] = score
        felter.update(kriterie_svar)
        felter["Kommentar"] = kommentar
        try:
            # Er radene i et gammelt format, ryddes de i arket først – ellers
            # kan 4.1–4.4 stå på to rader samtidig og telles dobbelt i Del 2.
            if steg in ("Kjøp", "Sporing", "Levering") and testkjop_trenger_opprydding(_lagrede_steg):
                skriv_oppdelte_testkjop_steg(sh, apnet_butikk, jurynavn, alle_steg)
            write_testkjop_steg(sh, apnet_butikk, jurynavn, steg, felter)
        except Exception as e:
            vis_feil("Kunne ikke lagre steget", e)
        else:
            st.toast("Lagret", icon=":material/check_circle:")
            st.rerun()


if _apent_steg:
    with st.container(border=True):
        st.markdown(f"### {_apent_steg}")
        _render_generisk_steg(_apent_steg)

# ─────────────────────────────────────────────
# Terningkast for hele testkjøpet (siste steg)
# ─────────────────────────────────────────────
TERNINGKAST_STEG = "Terningkast"
TERNING = {"1": "⚀", "2": "⚁", "3": "⚂", "4": "⚃", "5": "⚄", "6": "⚅"}
_terningkast = alle_steg.get(TERNINGKAST_STEG, {})
_terningkast_verdi = _terningkast.get("Score", "") if _terningkast.get("Score", "") in TERNING else ""

st.write("")
with st.container(border=True):
    st.markdown("### 🎲 Terningkast for hele testkjøpet")
    if "Pengene tilbake" not in alle_steg and not _terningkast_verdi:
        st.info(
            "Terningkastet gis helt til slutt – det åpnes når steget «Pengene tilbake» er lagret.",
            icon=":material/lock:",
        )
    else:
        st.caption("Ditt samlede inntrykk av hele kjøpsopplevelsen, fra kjøp til pengene er tilbake. 1 = svært dårlig, 6 = helt utmerket.")
        tk_key = f"tk_{apnet_butikk}_{jurynavn}_terningkast".replace(" ", "_")
        terning_valg = st.segmented_control(
            "Terningkast", list(TERNING), default=_terningkast_verdi or None, key=f"{tk_key}_verdi",
            format_func=lambda v: f"{TERNING[v]} {v}", label_visibility="collapsed",
        )
        terning_begrunnelse = st.text_area(
            "Begrunnelse", value=_terningkast.get("Kommentar", ""), key=f"{tk_key}_begrunnelse",
            placeholder="Kort begrunnelse for terningkastet …",
        )
        if st.button("Lagre terningkast", type="primary", icon=":material/casino:", key=f"{tk_key}_lagre"):
            if not terning_valg:
                st.warning("Velg et terningkast først.", icon=":material/warning:")
            else:
                try:
                    write_testkjop_steg(
                        sh, apnet_butikk, jurynavn, TERNINGKAST_STEG, {"Score": terning_valg, "Kommentar": terning_begrunnelse},
                    )
                except Exception as e:
                    vis_feil("Kunne ikke lagre terningkastet", e)
                else:
                    st.toast("Terningkast lagret", icon=":material/check_circle:")
                    st.rerun()


st.divider()

# ─────────────────────────────────────────────
# Oppsummering
# ─────────────────────────────────────────────
st.subheader("Oppsummering", anchor=False)


def _beregn_nokkeltall():
    """(liste av (etikett, verdi)-par, rødt_flagg) – delt mellom
    tekstoppsummeringen og PowerPoint-eksporten, så beregningen kun skjer
    ett sted."""
    linjer = []
    avvik = beregn_leveringsavvik(
        alle_steg.get("Kjøp", {}).get("Lovet leveringsdato", ""), alle_steg.get("Levering", {}).get("Faktisk leveringsdato", ""),
    )
    if avvik:
        linjer.append(("Leveringsavvik", avvik))

    kjede = _sporingskjede()
    til_terminal = _varighet(kjede[0][1], kjede[2][1])
    if til_terminal:
        linjer.append(("Bestilt → terminal", til_terminal))
    totalt = _varighet(kjede[0][1], kjede[3][1])
    if totalt:
        linjer.append(("Bestilt → levert", totalt))

    retur = alle_steg.get("Retur", {})
    pengene = alle_steg.get("Pengene tilbake", {})
    dager = beregn_dager_til_refusjon(retur.get("Tidspunkt", ""), pengene.get("Dato refusjon", ""))
    if dager is not None:
        linjer.append(("Dager til refusjon", f"{dager} dag{'er' if dager != 1 else ''}"))

    # Kun steg som fortsatt finnes – gamle rader fra fjernede steg skal ikke
    # dra snittet i noen retning.
    scorer = [
        float(d["Score"]) for steg in TIDSLINJE_STEG
        if (d := alle_steg.get(steg)) and d.get("Score", "").replace(".", "", 1).isdigit()
    ]
    if scorer:
        linjer.append(("Snitt score (alle steg)", f"{sum(scorer) / len(scorer):.1f}"))

    rodt_flagg = retur.get("Har returløsning") == "Nei, kunden må ordne selv"
    return linjer, rodt_flagg


def _utfylt(verdi):
    return bool(str(verdi or "").strip())


def _beregn_sjekkliste():
    """Sjekkliste for HELE testkjøpet: [(steg, [(punkt, utført), ...]), ...]
    i tidslinjens rekkefølge. Punktene er nøyaktig de feltene juryen fyller
    ut i hvert steg (STEG_FELT_SPEC) + at score/Bring-kriteriene er satt – slik at
    sjekklisten aldri kan drifte fra selve skjemaet. Kommentarer er
    valgfrie og telles derfor ikke med. Generell kommentar står som et
    eget punkt først."""
    liste = [("Generelt", [("Generell kommentar om butikken", _utfylt(alle_steg.get("Generell kommentar", {}).get("Kommentar")))])]
    for steg in TIDSLINJE_STEG:
        d = alle_steg.get(steg, {})
        punkter = [(label.rstrip("?"), _utfylt(d.get(felt))) for felt, _, label in STEG_FELT_SPEC.get(steg, [])]
        kriterier_steg = TESTKJOP_KRITERIER.get(steg, [])
        if kriterier_steg:
            # Bring-kriteriene: ett punkt for at alle kriteriene i steget er scoret.
            antall_scoret = sum(_utfylt(d.get(k)) for k in kriterier_steg)
            punkter.append((f"Kriterier scoret ({antall_scoret} av {len(kriterier_steg)})", antall_scoret == len(kriterier_steg)))
        else:
            punkter.append(("Score satt", _utfylt(d.get("Score"))))
        liste.append((steg, punkter))
    liste.append((TERNINGKAST_STEG, [("Terningkast gitt", bool(_terningkast_verdi))]))
    return liste


def _bygg_oppsummering_tekst(nokkeltall, rodt_flagg):
    linjer = [f"TESTKJØP – {apnet_butikk} ({jurynavn})", f"Status: {status}"]
    if _terningkast_verdi:
        begrunnelse = _terningkast.get("Kommentar", "")
        linjer.append(f"Terningkast: {TERNING[_terningkast_verdi]} {_terningkast_verdi} av 6" + (f" – {begrunnelse}" if begrunnelse else ""))
    linjer.append("")

    generell = alle_steg.get("Generell kommentar", {}).get("Kommentar", "")
    if generell:
        linjer.append(f"Generelt inntrykk: {generell}")
        linjer.append("")

    sjekkliste = _beregn_sjekkliste()
    antall_ok = sum(ok for _, punkter in sjekkliste for _, ok in punkter)
    antall_tot = sum(len(punkter) for _, punkter in sjekkliste)
    linjer.append(f"Sjekkliste ({antall_ok} av {antall_tot} punkter):")
    for steg, punkter in sjekkliste:
        ok_her = sum(ok for _, ok in punkter)
        d = alle_steg.get(steg, {})
        nar = f" – {d['Tidspunkt']}" if d.get("Tidspunkt") else ""
        score = f" – Score: {d['Score']}" if d.get("Score") else ""
        linjer.append(f"  {'✓' if ok_her == len(punkter) else '○'} {steg} ({ok_her}/{len(punkter)}){nar}{score}")
        for punkt, ok in punkter:
            linjer.append(f"      {'☑' if ok else '☐'} {punkt}")
    linjer.append("")

    for etikett, verdi in nokkeltall:
        linjer.append(f"{etikett}: {verdi}")

    if rodt_flagg:
        linjer.append("🚩 RØDT FLAGG: Ingen returløsning – kunden må ordne returen selv.")

    linjer.append("")
    linjer.append("Kommentarer:")
    for steg in TIDSLINJE_STEG:
        d = alle_steg.get(steg)
        if d and d.get("Kommentar"):
            linjer.append(f"  {steg}: {d['Kommentar']}")

    return "\n".join(linjer)


def _render_oppsummering_kort(nokkeltall, rodt_flagg):
    """Samme informasjon som _bygg_oppsummering_tekst (brukt til kopiering
    og PowerPoint-eksport), men vist strukturert i appen i stedet for en
    rå monospace-tekstblokk. Fritekst fra brukeren escapes siden dette
    rendres med unsafe_allow_html=True."""
    farge = STATUS_FARGE_TK.get(status, "#888")
    deler = [
        '<div class="tk-oppsummering">',
        '<div class="tk-opp-header">',
        f'<div class="tk-opp-butikk">{_escape(apnet_butikk)}</div>',
        '<div class="tk-opp-header-hoyre">'
        + (f'<span class="tk-opp-terning" title="Terningkast {_terningkast_verdi} av 6">{TERNING[_terningkast_verdi]} {_terningkast_verdi}</span>' if _terningkast_verdi else "")
        + f'<span class="status-merkelapp" style="background:color-mix(in srgb, {farge} 12%, transparent);color:{farge};">{_escape(status)}</span>'
        + "</div>",
        "</div>",
    ]

    generell = alle_steg.get("Generell kommentar", {}).get("Kommentar", "")
    if generell:
        deler.append(f'<div class="tk-opp-sitat">«{_escape(generell)}»</div>')

    # Sjekklisten som en koblet stepper (sirkel per steg, forbundet med en
    # loddrett linje): grønn ✓ når alle punktene i steget er utført, gul med
    # antall når det er påbegynt, grå med stegnummer når ingenting er gjort.
    # Under hvert steg står underpunktene, krysset av enkeltvis.
    sjekkliste = _beregn_sjekkliste()
    antall_ok = sum(ok for _, punkter in sjekkliste for _, ok in punkter)
    antall_tot = sum(len(punkter) for _, punkter in sjekkliste)
    andel = antall_ok / antall_tot if antall_tot else 0
    deler.append(
        f'<div class="tk-opp-seksjon-tittel">Sjekkliste for testkjøpet</div>'
        f'<div class="tk-opp-fremdrift"><div class="fremdrift-bakgrunn"><div class="fremdrift-fyll" style="width:{andel * 100:.0f}%;"></div></div>'
        f'<div class="tk-opp-fremdrift-tekst">{antall_ok} av {antall_tot} punkter</div></div>'
        '<div class="tk-opp-tidslinje">'
    )
    siste_indeks = len(sjekkliste) - 1
    for i, (steg, punkter) in enumerate(sjekkliste):
        ok_her = sum(ok for _, ok in punkter)
        if ok_her == len(punkter):
            dot_klasse, dot_innhold = " ferdig", "✓"
        elif ok_her:
            dot_klasse, dot_innhold = " delvis", str(i) if i else "•"
        else:
            dot_klasse, dot_innhold = "", str(i) if i else "•"
        linje_html = f'<div class="tk-opp-linje{" ferdig" if dot_klasse == " ferdig" else ""}"></div>' if i < siste_indeks else ""
        score = alle_steg.get(steg, {}).get("Score")
        meta = f"{ok_her} av {len(punkter)}" + (f" · Score {_escape(str(score))}" if score else "")
        punkt_html = "".join(
            f'<li class="tk-opp-punkt{" ok" if ok else ""}"><span class="tk-opp-boks">{"✓" if ok else ""}</span>{_escape(punkt)}</li>'
            for punkt, ok in punkter
        )
        innhold_stil = ' style="padding-bottom:0"' if i == siste_indeks else ""
        deler.append(
            f'<div class="tk-opp-steg">'
            f'<div class="tk-opp-dot-col"><div class="tk-opp-dot{dot_klasse}">{dot_innhold}</div>{linje_html}</div>'
            f'<div class="tk-opp-steg-innhold"{innhold_stil}>'
            f'<div class="tk-opp-steg-navn{" tk-dempet" if not ok_her else ""}">{_escape(steg)}</div>'
            f'<div class="tk-opp-steg-score">{meta}</div>'
            f'<ul class="tk-opp-punkter">{punkt_html}</ul></div>'
            f"</div>"
        )
    deler.append("</div>")

    if nokkeltall:
        deler.append('<div class="tk-opp-seksjon-tittel">Nøkkeltall</div><div class="tk-opp-nokkeltall">')
        for etikett, verdi in nokkeltall:
            deler.append(
                f'<div class="tk-opp-stat"><div class="tk-opp-stat-label">{_escape(etikett)}</div>'
                f'<div class="tk-opp-stat-verdi">{_escape(str(verdi))}</div></div>'
            )
        deler.append("</div>")

    if rodt_flagg:
        deler.append('<div class="tk-opp-flagg">🚩 Ingen returløsning – kunden må ordne returen selv.</div>')

    if _terningkast_verdi:
        begrunnelse = _terningkast.get("Kommentar", "")
        deler.append(
            '<div class="tk-opp-seksjon-tittel">Terningkast</div><div class="tk-opp-terningkast">'
            f'<div class="tk-opp-terning-stor">{TERNING[_terningkast_verdi]}</div>'
            f'<div><div class="tk-opp-stat-verdi">{_terningkast_verdi} av 6</div>'
            + (f'<div class="tk-opp-terning-begrunnelse">{_escape(begrunnelse)}</div>' if begrunnelse else "")
            + "</div></div>"
        )

    if rodt_flagg:
        deler.append('<div class="tk-opp-flagg">🚩 Ingen returløsning – kunden må ordne returen selv.</div>')

    kommentarer = [(s, alle_steg[s]["Kommentar"]) for s in TIDSLINJE_STEG if alle_steg.get(s, {}).get("Kommentar")]
    if kommentarer:
        deler.append('<div class="tk-opp-seksjon-tittel">Kommentarer</div><div class="tk-opp-kommentarer">')
        for steg, tekst in kommentarer:
            deler.append(f'<div class="tk-opp-kommentar"><b>{_escape(steg)}:</b> {_escape(tekst)}</div>')
        deler.append("</div>")

    deler.append("</div>")
    st.markdown("".join(deler), unsafe_allow_html=True)


_nokkeltall, _rodt_flagg = _beregn_nokkeltall()
oppsummering_tekst = _bygg_oppsummering_tekst(_nokkeltall, _rodt_flagg)
_render_oppsummering_kort(_nokkeltall, _rodt_flagg)
st.write("")
kc1, kc2 = st.columns(2)
with kc1:
    kopier_knapp(oppsummering_tekst)
with kc2:
    try:
        pptx_bytes = bygg_testkjop_slide(
            apnet_butikk, jurynavn, status, alle_steg, TIDSLINJE_STEG, _nokkeltall, _rodt_flagg,
            generell_kommentar=alle_steg.get("Generell kommentar", {}).get("Kommentar", ""),
            terningkast=_terningkast_verdi, terningkast_begrunnelse=_terningkast.get("Kommentar", ""),
        )
        st.download_button(
            "Last ned som PowerPoint", data=pptx_bytes, file_name=f"testkjop_{apnet_butikk}.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            icon=":material/slideshow:",
        )
    except Exception as e:
        vis_feil("Kunne ikke lage PowerPoint-slide", e)

// Ersatzsprüche, wenn keine KI-Antwort da ist. Platzhalter: {reps}, {stage}.
// Form: { <monsterId>: { spawn, low, kill }, boss: { ...Ersatz für unbekannte Monster }, coach: { setEnd } }
export default {
  schleim: {
    spawn: ['Plitsch, platsch, hier bin ich!', 'Na, bereit für eine Dusche?', 'Ich glibbere dich in Grund und Boden.'],
    low: ['Ich verliere gerade Schleim!', 'Hey, das war mein bester Glibber!', 'Ich schrumpfe, aber ich gebe nicht auf.'],
    kill: ['Splotsch, ich bin Pfütze.', 'Wisch mich bitte nicht auf.', 'Das war frech von dir.'],
  },
  pilzgolem: {
    spawn: ['Gähn, wer weckt mich da?', 'Der Wald war ruhiger.', 'Stufe {stage}, hm, früher war mehr Moos.'],
    low: ['Ich spüre es in meinen Sporen.', 'Weise Pilze fallen auch mal um.', 'Gähn, das tat fast weh.'],
    kill: ['Ich lege mich wieder schlafen.', 'Weisheit wächst nach.', 'Gute Nacht, Muskelmensch.'],
  },
  steintroll: {
    spawn: ['Ich Stein, du klein!', 'Ich bin stärker als jeder Fels.', 'Wer ist da? Ich vergessen.'],
    low: ['Autsch, Stein hat Risse!', 'Hey, das war mein Zeh!', 'Ich denke, das tut weh.'],
    kill: ['Ich bröckle nur ein bisschen.', 'Wer hat den Berg umgeworfen?', 'Ich komme wieder, glaube ich.'],
  },
  glutkaefer: {
    spawn: ['Los los los, ich brenne!', 'Heiß heiß heiß, fang an!', 'Nicht trödeln, ich glühe!'],
    low: ['Ich verglühe, schneller!', 'Mein Feuer flackert!', 'Hilfe, ich werde kalt!'],
    kill: ['Pffft, aus die Glut.', 'Zu schnell, viel zu schnell!', 'Ich zünde dich später an!'],
  },
  moorkroete: {
    spawn: ['Quak. Was willst du hier?', 'Quak, schon wieder Besuch.', 'Mürrisch quak, mach schnell.'],
    low: ['Quak, das gibt blaue Flecken.', 'Quakquak, nicht so fest!', 'Ich hab schlechte Laune, quak.'],
    kill: ['Quak. Endlich Ruhe.', 'Ich ziehe in einen anderen Sumpf.', 'Quak, das merke ich mir.'],
  },
  eisgeist: {
    spawn: ['Spürst du die Kälte?', 'Ich bin schon lange hier.', 'Dein Atem wird zu Nebel.'],
    low: ['Das Eis bekommt Risse.', 'Selbst Geister können schmelzen.', 'Du weißt nicht, was kommt.'],
    kill: ['Ich löse mich im Wind auf.', 'Wir sehen uns im Winter.', 'Kälte vergisst nie.'],
  },
  schattendrache: {
    spawn: ['Verneige dich vor meiner Pracht!', 'Der Schatten fällt auf Stufe {stage}.', 'Ich bin der schönste Drache der Nacht.'],
    boss: ['Zittere, ich bin der Boss!', 'Bewundere meine Flügel, dann stirb.', 'Das wird ein dramatischer Kampf!'],
    low: ['Meine Schuppen, meine schönen Schuppen!', 'Das ist ein Skandal!', 'Ich sterbe nicht ohne großen Auftritt.'],
    kill: ['Mein letzter Akt, Vorhang zu.', 'Die Welt wird mich vermissen.', 'Wie tragisch, wie schön.'],
  },
  schmiedegolem: {
    spawn: ['Hört ihr meinen Hammer?', 'Ich schmiede dich zu Schrott!', 'Bumm! Das war nur das Vorspiel.'],
    boss: ['Mein Hammer, mein Gesetz!', 'Bumm bumm bumm, ich bin der Boss!', 'Zeig mir deine Liegestütze!'],
    low: ['Mein Hammer wackelt!', 'Das ist eine Delle in meinem Stolz!', 'Ich schlage trotzdem weiter zu!'],
    kill: ['Mein Amboss wird dich rächen.', 'Gut geschlagen, Schmiedeschüler.', 'Das Feuer geht aus, bumm.'],
  },
  boss: {
    spawn: ['Hier endet dein Weg!', 'Ich bin der Boss auf Stufe {stage}.', 'Mach dich bereit!'],
    boss: ['Hier endet dein Weg!', 'Ich bin der Boss auf Stufe {stage}.', 'Mach dich bereit!'],
    low: ['Das tut weh!', 'Ich gebe nicht auf!', 'Nicht schlecht für einen Menschen.'],
    kill: ['Du hast mich besiegt.', 'Gut gemacht.', 'Beim nächsten Mal gewinne ich.'],
  },
  coach: {
    setEnd: [
      '{reps} Stück, nicht schlecht. Trink einen Schluck.',
      'Gut gemacht, {reps} saubere Wiederholungen.',
      'Atme durch, Schmiedeschüler, gleich der nächste Satz.',
    ],
  },
};

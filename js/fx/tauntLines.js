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
  skelett: {
    spawn: ['Klapper klapper, Haltung annehmen!', 'Ich habe Knochen, du hast Muskeln.', 'Wache steht, Eindringling!'],
    low: ['Meine Rippen klappern!', 'Wo ist mein Arm hin?', 'Ich falle gleich auseinander.'],
    kill: ['Ein Haufen Knochen, wie peinlich.', 'Klapper. Aus.', 'Setz mich bitte wieder zusammen.'],
  },
  knochenhund: {
    spawn: ['Wuff! Hast du einen Knochen?', 'Ich buddel dich ein!', 'Wuff wuff, spielen!'],
    low: ['Jaul, das war gemein!', 'Mein Schwanz wackelt nicht mehr.', 'Wuff, ich brauche Pause.'],
    kill: ['Ich verbuddel mich selbst.', 'Wuff. Guter Mensch.', 'Bring mir das Stöckchen später.'],
  },
  mumie: {
    spawn: ['Wer stört meine tausendjährige Ruhe?', 'Ich bin älter als dein Ur-Opa.', 'Meine Binden sind frisch gewickelt.'],
    low: ['Meine Binden lösen sich!', 'So behandelt man keine Königin!', 'Das gibt einen Fluch!'],
    kill: ['Zurück in den Sarkophag.', 'Weck mich in tausend Jahren.', 'Wie respektlos.'],
  },
  gruftspinne: {
    spawn: ['Hihi, ein neues Netz für dich.', 'Acht Beine, alle bereit.', 'Ich wohne hier schon lange.'],
    low: ['Mein Netz reißt!', 'Hihi, das kitzelt nicht mehr.', 'Nur noch sieben Beine!'],
    kill: ['Ich krabbel davon.', 'Das Netz vergisst dich nicht.', 'Hihi, gut gespielt.'],
  },
  irrlicht: {
    spawn: ['Folge mir, folge mir…', 'Ich leuchte nur für dich.', 'Psst, hier entlang.'],
    low: ['Mein Licht flackert…', 'Nicht auspusten!', 'Ich werde ganz blass.'],
    kill: ['Puff, verloschen.', 'Ich leuchte woanders weiter.', 'Du hast dich nicht verirrt.'],
  },
  ghul: {
    spawn: ['Mampf, hab ich Hunger!', 'Riechst du lecker!', 'Schmatz, wer kommt da?'],
    low: ['Ich hab zu wenig gegessen!', 'Mein Magen knurrt vor Schmerz.', 'Nicht so fest, schmatz!'],
    kill: ['Mit leerem Magen verloren.', 'Schmatz. Aus.', 'Das nächste Mal esse ich vorher.'],
  },
  lich: {
    spawn: ['Mein Wissen ist älter als die Sterne.', 'Stufe {stage}? Wie niedlich.', 'Ich habe tausend Bücher gelesen.'],
    boss: ['Knie nieder vor dem Lich!', 'Meine Magie ist ewig!', 'Ein Sterblicher wagt es?'],
    low: ['Unmöglich, meine Formel war perfekt!', 'Mein Seelengefäß bebt!', 'Das steht in keinem Buch!'],
    kill: ['Ich schreibe eine Beschwerde.', 'Ein Lich stirbt nie ganz.', 'Beeindruckend, für einen Sterblichen.'],
  },
  knochendrache: {
    spawn: ['Die Gruft erzittert.', 'Ich flog schon, als Berge jung waren.', 'Spürst du meinen kalten Atem?'],
    boss: ['Die Knochen der Alten erwachen!', 'Ich bin der Herr der Gruft!', 'Tritt vor, wenn du dich traust.'],
    low: ['Meine alten Knochen ächzen!', 'Das hat seit Jahrhunderten keiner geschafft!', 'Ich zerfalle… noch nicht!'],
    kill: ['Zurück in den ewigen Schlaf.', 'Die Gruft gehört dir.', 'Ein würdiger Gegner.'],
  },
  lavawurm: {
    spawn: ['Blubb. Ich bin warm.', 'Ich krieche aus der Lava.', 'Langsam, aber heiß.'],
    low: ['Blubb, ich kühle ab!', 'Meine Lava wird zu Stein.', 'Nicht so schnell, blubb.'],
    kill: ['Blubb… erstarrt.', 'Zurück in den Vulkan.', 'Warm war es trotzdem.'],
  },
  feuerimp: {
    spawn: ['Hihi, Feuer frei!', 'Ich zünd dir die Socken an!', 'Klein, aber gemein!'],
    low: ['Au, meine Hörnchen!', 'Das ist nicht lustig!', 'Hihi… nein, doch nicht.'],
    kill: ['Pfft, ausgepustet.', 'Ich petze beim Chef!', 'Hihi, nächstes Mal.'],
  },
  magmakrabbe: {
    spawn: ['Klack klack, Scheren hoch!', 'Seitwärts zum Sieg!', 'Meine Schale ist glühend heiß.'],
    low: ['Meine Schale bröckelt!', 'Klack, das tat weh!', 'Ich krabbel gleich weg!'],
    kill: ['Klack. Zerbrochen.', 'Ich such mir einen neuen Panzer.', 'Seitwärts ins Aus.'],
  },
  aschegeist: {
    spawn: ['Alles wird zu Asche…', 'Ich war einmal ein Feuer.', 'Atme mich nicht ein.'],
    low: ['Ich zerstäube…', 'Der Wind trägt mich fort.', 'Nur noch Rauch.'],
    kill: ['Asche zu Asche.', 'Ich weh davon.', 'Ein letzter Funke.'],
  },
  salamander: {
    spawn: ['Sieh, wie meine Schuppen glühen!', 'Schnell wie eine Flamme!', 'Bewundere mich ruhig.'],
    low: ['Meine schönen Schuppen!', 'Ich bin zu hübsch dafür!', 'Zu flink für dich… fast.'],
    kill: ['Ich wachse nach, du wirst sehen.', 'Wie unelegant.', 'Ab in die Glut.'],
  },
  hoellenhund: {
    spawn: ['Wuff wuff wuff, drei Köpfe, drei Mal Hunger!', 'Grrr, Besuch!', 'Wer wirft den Feuerball?'],
    low: ['Jaul, alle Köpfe tun weh!', 'Grr, nicht so fest!', 'Ein Kopf will schon heim.'],
    kill: ['Wuff… Platz.', 'Drei Köpfe, null Siege.', 'Guter Kampf, wuff.'],
  },
  feuertitan: {
    spawn: ['Der Berg erhebt sich!', 'Spür das Beben, Stufe {stage}!', 'Ich bin das Feuer der Welt.'],
    boss: ['Der Titan erwacht!', 'Brenne vor meiner Macht!', 'Kein Fels hält mich auf!'],
    low: ['Mein Feuer wankt!', 'Das ist ein Erdbeben… in mir!', 'Unmöglich, ich bin ein Titan!'],
    kill: ['Der Vulkan schläft wieder.', 'Du hast einen Titan gestürzt.', 'Asche… zum Sieger.'],
  },
  daemonenfuerst: {
    spawn: ['Willkommen in meinem Reich!', 'Applaus für den Fürsten!', 'Ich habe dich schon erwartet.'],
    boss: ['Der Fürst betritt die Bühne!', 'Verbeuge dich, Sterblicher!', 'Das Finale beginnt!'],
    low: ['Das war nicht im Drehbuch!', 'Meine Krone wackelt!', 'Wie unverschämt!'],
    kill: ['Vorhang… für mich?', 'Ein großartiger Abgang.', 'Die Hölle gehört dir, bis ich wiederkomme.'],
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

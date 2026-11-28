from pathlib import Path
import re
p=Path(__file__).parent/'Sources/HermesControl.swift';s=p.read_text()
info='''struct SettingInfoButton: View {
    let title: String
    let explanation: String
    @State private var showing = false
    var body: some View {
        Button { showing.toggle() } label: {
            Image(systemName: "info.circle").foregroundStyle(.secondary)
        }.buttonStyle(.plain).help("About " + title)
        .accessibilityLabel("About " + title)
        .popover(isPresented: $showing, arrowEdge: .trailing) {
            VStack(alignment: .leading, spacing: 10) {
                Text(title).font(.headline)
                Text(explanation).font(.callout).fixedSize(horizontal: false, vertical: true)
            }.padding(18).frame(width: 350)
        }
    }
}

'''
s=s.replace('struct ControlSettingsView: View {',info+'struct ControlSettingsView: View {')
# Keep string-backed validated preferences; sliders use integer-step bindings.
for prefix,title in [('Use whole minutes','Stage time limits'),('1–100 searches','Web research'),('Agent roles and criticism','Active workers'),('2–16 GB','Free RAM reserve')]:
 pat=r'\s*Text\("('+re.escape(prefix)+r'[^"\n]*)"\)\.font\(\.callout\)\.foregroundStyle\(\.secondary\)\.fixedSize\(horizontal: false, vertical: true\)'
 m=re.search(pat,s);assert m,prefix;explanation=m.group(1);s=s[:m.start()]+s[m.end():]
 header='HStack { Text("'+title+'").font(.headline); SettingInfoButton(title: "'+title+'", explanation: "'+explanation+'"); Spacer() }'
 if title=='Active workers':s=s.replace('                Picker("Active workers", selection: $workers) {','                '+header+'\n                Picker("Active workers", selection: $workers) {')
 else:
  needle='Text("'+title+'").font(.headline)';assert needle in s;s=s.replace(needle,header,1)
s=s.replace('HStack { Text("Web searches per stage"); Spacer(); TextField("Searches", text: $searches).frame(width: 75) }','HStack { Text("Searches per stage"); Spacer(); Text(searches).monospacedDigit() }\n                Slider(value: Binding(get: { Double(searches) ?? 5 }, set: { searches = String(Int($0.rounded())) }), in: 1...100, step: 1).labelsHidden().accessibilityLabel("Web searches per stage").accessibilityValue(searches + " searches")')
s=s.replace('HStack { Text("Keep available for the Mac"); Spacer(); TextField("GB", text: $freeRam).frame(width: 75); Text("GB") }','HStack { Text("Keep available for the Mac"); Spacer(); Text(freeRam + " GB").monospacedDigit() }\n                Slider(value: Binding(get: { Double(freeRam) ?? 4 }, set: { freeRam = String(Int($0.rounded())) }), in: 2...16, step: 1).labelsHidden().accessibilityLabel("Free RAM reserve").accessibilityValue(freeRam + " gigabytes")')
p.write_text(s)
p=Path(__file__).parent/'patch_release.py';s=p.read_text().replace('1.8.1','1.8.2').replace("['CFBundleVersion']='21'","['CFBundleVersion']='22'");p.write_text(s)

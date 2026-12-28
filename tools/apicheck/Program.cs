// apicheck <mod.dll> <folder with sts2.dll, GodotSharp.dll, 0Harmony.dll>
// Confirms that a compiled mod will load on a given game version: every game type/member it references exists,
// every Harmony patch target exists, and the patch methods' parameter names match the game's.
using Mono.Cecil;

var res = new DefaultAssemblyResolver();
res.AddSearchDirectory(args[1]);
res.AddSearchDirectory(Path.GetDirectoryName(typeof(object).Assembly.Location)!);
var mod = ModuleDefinition.ReadModule(args[0], new ReaderParameters { AssemblyResolver = res });
int bad = 0, refs = 0, patches = 0;
void Bad(string s) { bad++; Console.WriteLine("  PROBLEM: " + s); }

foreach (var r in mod.GetTypeReferences().Cast<MemberReference>().Concat(mod.GetMemberReferences()))
{
    refs++;
    IMemberDefinition? d = null;
    try { d = r.Resolve(); } catch (AssemblyResolutionException e) { Bad(e.Message); continue; }
    if (d == null) Bad("missing " + r.FullName);
}

foreach (var t in mod.GetTypes())
foreach (var a in t.CustomAttributes.Where(a => a.AttributeType.Name == "HarmonyPatch"))
{
    patches++;
    var c = a.ConstructorArguments;
    if (c.Count < 2 || c[0].Value is not TypeReference tr || c[1].Value is not string name) { Bad($"{t.Name}: unsupported patch form"); continue; }
    var argTypes = c.Count > 2 && c[2].Value is CustomAttributeArgument[] arr
        ? arr.Select(x => (x.Value is CustomAttributeArgument i ? i.Value : x.Value) as TypeReference).Select(x => x!.FullName).ToArray() : null;
    var target = tr.Resolve()?.Methods.Where(m => m.Name == name &&
        (argTypes == null || m.Parameters.Select(p => p.ParameterType.FullName).SequenceEqual(argTypes))).ToList();
    if (target == null || target.Count != 1) { Bad($"{t.Name}: {target?.Count ?? 0} matches for {tr.Name}.{name}"); continue; }
    foreach (var m in t.Methods.Where(m => m.Name is "Prefix" or "Postfix"))
    foreach (var p in m.Parameters.Where(p => !p.Name.StartsWith("__")))
    {
        var gp = target[0].Parameters.FirstOrDefault(x => x.Name == p.Name);
        if (gp == null) Bad($"{t.Name}.{m.Name}: {tr.Name}.{name} has no parameter '{p.Name}' (has {string.Join(", ", target[0].Parameters.Select(x => x.Name))})");
        else if (gp.ParameterType.FullName != p.ParameterType.FullName) Bad($"{t.Name}.{m.Name}: '{p.Name}' is {gp.ParameterType.FullName}");
    }
}
Console.WriteLine($"{(bad == 0 ? "OK" : "FAILED")}: {refs} references, {patches} patches, {bad} problems ({args[1]})");
return bad == 0 ? 0 : 1;

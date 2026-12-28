package dev.hoghm.idea;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.intellij.openapi.application.ApplicationInfo;
import com.intellij.openapi.application.ReadAction;
import com.intellij.openapi.editor.Document;
import com.intellij.openapi.project.Project;
import com.intellij.openapi.roots.ProjectFileIndex;
import com.intellij.openapi.vfs.VirtualFile;
import com.intellij.psi.*;
import com.intellij.psi.search.GlobalSearchScope;
import com.intellij.psi.search.searches.MethodReferencesSearch;
import com.intellij.psi.util.PsiTreeUtil;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.*;
import java.util.*;

/** The callers of a Java method, as "Find Usages" would find them. Only names, places and a short sum of the code leave this class. */
final class JavaIndex implements CodeIndex {
    private static final int MOST=300;
    private final Project project;

    JavaIndex(Project project) { this.project=project; }

    @Override public JsonObject callers(String name,Path folder) {
        return ReadAction.nonBlocking(()->find(name,folder)).inSmartMode(project).withDocumentsCommitted(project).executeSynchronously();
    }

    private JsonObject find(String name,Path folder) {
        int dot=name.lastIndexOf('.');
        if(dot<1) return CodeIndex.no("“"+name+"” is no full name. It must look like shop.core.Prices.of");
        GlobalSearchScope scope=GlobalSearchScope.projectScope(project);
        List<PsiMethod> methods=new ArrayList<>();
        for(PsiClass c:JavaPsiFacade.getInstance(project).findClasses(name.substring(0,dot),scope))
            if(inside(c,folder)) methods.addAll(List.of(c.findMethodsByName(name.substring(dot+1),false)));
        if(methods.isEmpty()) return CodeIndex.no("There is no method "+name+" in the sources of this project. Is its folder marked as a source folder?");
        JsonObject out=new JsonObject();
        out.addProperty("ok",true);
        out.addProperty("ide",ApplicationInfo.getInstance().getFullApplicationName());
        PsiMethod first=methods.getFirst();
        PsiElement at=first.getNameIdentifier()==null?first:first.getNameIdentifier();
        out.add("target",place(name,at,sum(methods),folder));
        JsonArray callers=new JsonArray();
        for(var use:uses(methods,scope).entrySet()) {
            JsonObject c=place(nameOf(use.getKey()),use.getValue(),sum(List.of(use.getKey())),folder);
            JsonArray above=new JsonArray();
            if(use.getKey() instanceof PsiMethod m && !c.get("test").getAsBoolean())
                for(var next:uses(List.of(m),scope).entrySet()) {
                    JsonObject u=place(nameOf(next.getKey()),next.getValue(),sum(List.of(next.getKey())),folder);
                    if(!u.get("test").getAsBoolean()) above.add(u);
                }
            c.add("usedBy",above);
            callers.add(c);
        }
        out.add("callers",callers);
        return out;
    }

    /** Who uses these methods, and where first. */
    private Map<PsiElement,PsiElement> uses(List<PsiMethod> methods,GlobalSearchScope scope) {
        Map<PsiElement,PsiElement> out=new LinkedHashMap<>();
        for(PsiMethod m:methods) for(PsiReference r:MethodReferencesSearch.search(m,scope,true).findAll()) {
            PsiElement e=r.getElement();
            if(out.size()>=MOST || PsiTreeUtil.getParentOfType(e,PsiImportStatementBase.class)!=null) continue;
            PsiElement who=around(e);
            if(!methods.contains(who)) out.putIfAbsent(who,e);
        }
        List<Map.Entry<PsiElement,PsiElement>> sorted=new ArrayList<>(out.entrySet());
        sorted.sort(Comparator.comparing(x->nameOf(x.getKey())));
        Map<PsiElement,PsiElement> result=new LinkedHashMap<>();
        for(var x:sorted) result.put(x.getKey(),x.getValue());
        return result;
    }

    /** The named method, field or class around a place; a lambda or a class without a name belongs to the method that it is in. Another language: its file. */
    private static PsiElement around(PsiElement e) {
        PsiMember m=PsiTreeUtil.getParentOfType(e,PsiMethod.class,PsiField.class,PsiClass.class);
        while(m!=null && (m instanceof PsiClass c?c.getName()==null || c instanceof PsiTypeParameter:m.getContainingClass()==null || m.getContainingClass().getName()==null))
            m=PsiTreeUtil.getParentOfType(m,PsiMethod.class,PsiField.class,PsiClass.class);
        return m==null?e.getContainingFile():m;
    }

    private static String nameOf(PsiElement e) {
        if(e instanceof PsiClass c) return Objects.toString(c.getQualifiedName(),c.getName());
        if(e instanceof PsiMember m && m.getContainingClass()!=null) return nameOf(m.getContainingClass())+"."+m.getName();
        return e instanceof PsiFile f?f.getName():"?";
    }

    private boolean inside(PsiElement e,Path folder) {
        VirtualFile f=e.getContainingFile()==null?null:e.getContainingFile().getVirtualFile();
        return f!=null && f.isInLocalFileSystem() && f.toNioPath().startsWith(folder);
    }

    private JsonObject place(String name,PsiElement at,String code,Path folder) {
        PsiFile file=at.getContainingFile();
        VirtualFile f=file.getOriginalFile().getVirtualFile();
        Document d=PsiDocumentManager.getInstance(project).getDocument(file);
        Path path=f.toNioPath();
        JsonObject o=new JsonObject();
        o.addProperty("name",name);
        o.addProperty("file",(path.startsWith(folder)?folder.relativize(path):path).toString().replace('\\','/'));
        o.addProperty("line",d==null?1:d.getLineNumber(at.getTextRange().getStartOffset())+1);
        o.addProperty("code",code);
        o.addProperty("test",ProjectFileIndex.getInstance(project).isInTestSourceContent(f));
        return o;
    }

    /** A short sum of the text; spaces and line ends don't count. */
    private static String sum(List<? extends PsiElement> parts) {
        try {
            MessageDigest d=MessageDigest.getInstance("SHA-256");
            for(PsiElement p:parts) d.update(p.getText().strip().replaceAll("\\s+"," ").getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(d.digest(),0,8);
        } catch(NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}

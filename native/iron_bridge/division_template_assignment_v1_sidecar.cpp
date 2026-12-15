// Reuse the own templates and deployed divisions reader; this DLL registers only assignment.
#define DllMain DivisionTemplateV3NotEntry
#include "division_template_v3_sidecar.cpp"
#undef DllMain
#include "game_build.hpp"

namespace iron::division_template_assignment {
namespace base = iron::division_template;
using base::A;
using base::array;
using base::engine;
using base::failure;
using base::handle;
using base::json_quote;
using base::number;
using base::read;
using base::typed;
using Handle = std::uint64_t;
constexpr char operation[] = "native_division_template_assignment_v1";
A registered_image{};

bool identity(A image,A pointer,Handle& id) {
    if (!pointer) { id=0; return true; }
    return typed(image,pointer,0x29cc350) && read(pointer+8,id) && (id>>32)
        && engine<base::Resolve>(image,0x2284870)(&id)==reinterpret_cast<void*>(pointer);
}

struct Link {
    Handle unit{}, primary{}, secondary{};
};

bool links(A image,const base::Snapshot& snapshot,std::vector<Link>& values) {
    for (const auto& unit:snapshot.units) {
        Link row{unit.id};
        if (!identity(image,unit.primary,row.primary) || !identity(image,unit.secondary,row.secondary)) return false;
        values.push_back(row);
    }
    std::sort(values.begin(),values.end(),[](const auto& first,const auto& next){return first.unit<next.unit;});
    return std::adjacent_find(values.begin(),values.end(),[](const auto& a,const auto& b){return a.unit==b.unit;})==values.end();
}

void describe_links(std::ostream& out,const std::vector<Link>& rows) {
    out << '[';
    for (std::size_t index=0;index<rows.size();++index) {
        if (index) out << ',';
        const auto& row=rows[index];
        out << "{\"unit_handle\":" << json_quote(handle(row.unit))
            << ",\"primary_template_handle\":" << json_quote(handle(row.primary))
            << ",\"secondary_template_handle\":" << json_quote(handle(row.secondary)) << '}';
    }
    out << ']';
}

bool selection(std::string_view input,Handle target,const std::vector<Link>& observed,std::vector<Link>& selected) {
    while (!input.empty()) {
        const auto comma=input.find(',');
        const auto entry=input.substr(0,comma);
        const auto colon=entry.find(':');
        Handle unit{}, prior{};
        if (colon==entry.npos || !number(entry.substr(0,colon),unit,16)
            || !number(entry.substr(colon+1),prior,16) || prior==target
            || (!selected.empty() && selected.back().unit>=unit)) return false;
        const auto row=std::lower_bound(observed.begin(),observed.end(),unit,[](const auto& item,Handle value){return item.unit<value;});
        if (row==observed.end() || row->unit!=unit || row->primary!=prior) return false;
        selected.push_back(*row);
        if (comma==input.npos) break;
        input.remove_prefix(comma+1);
        if (input.empty()) return false;
    }
    return !selected.empty();
}

std::string request(A image,std::string_view payload) {
    const auto args=base::words(payload);
    if (args.size()==1 && args[0]=="status")
        return "{\"ok\":true,\"operation\":\"native_division_template_assignment_v1\",\"ready\":true,"
               "\"normal_command_queue\":true,\"stock_deployed_template_assignment\":true}";
    const bool list=args.size()==2 && args[0]=="list";
    const bool post=!args.empty() && args[0]=="normalPost";
    if ((!list && !(args.size()==5 && (post || args[0]=="build"))) || args[1].size()!=3
        || args[1].find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ")!=args[1].npos)
        return failure("expected list TAG or build/normalPost TAG date target unit:old,...");
    A state{}, clock{};
    int date{};
    if (!read(image+0x33dd6b0,state) || !read(state+0x468,date) || date<=0
        || !read(image+0x33ddb10,clock) || !typed(image,clock,0x29e58d8))
        return failure("active date or command context unavailable");
    base::Snapshot before;
    std::string error;
    std::vector<Link> observed;
    if (!base::snapshot(image,args[1],date,before,error)) return failure(error);
    if (!links(image,before,observed)) return failure("deployed template links are incomplete");
    std::ostringstream out;
    out << std::boolalpha << "{\"ok\":true,\"operation\":" << json_quote(operation)
        << ",\"country\":" << json_quote(args[1]) << ",\"date_raw\":" << date
        << ",\"paused\":true,\"played\":true";
    if (list) {
        out << ",\"templates\":[";
        for (std::size_t i=0;i<before.templates.size();++i) {
            if (i) out << ',';
            const auto& row=before.templates[i];
            out << "{\"template_handle\":" << json_quote(handle(row.id)) << ",\"name\":" << json_quote(row.name) << '}';
        }
        out << "],\"units\":";
        describe_links(out,observed);
        return out.str()+'}';
    }
    int expected_date{};
    Handle target_id{};
    std::vector<Link> selected;
    if (!number(args[2],expected_date) || expected_date!=date || !number(args[3],target_id,16)
        || !selection(args[4],target_id,observed,selected)) return failure("stale date, primary template, or unit selection");
    const auto target=std::find_if(before.templates.begin(),before.templates.end(),
                                   [target_id](const auto& row){return row.id==target_id;});
    if (target==before.templates.end()) return failure("choose a currently owned existing template");

    std::vector<Handle> refs;
    for (const auto& row:selected) refs.push_back(row.unit);
    const int count=static_cast<int>(refs.size());
    // The original constructor copies these references; caller storage stays ours.
    struct SelectedRefs { const Handle* data; int capacity,count; A allocator; } input{refs.data(),count,count,0};
    using Queue = void* (__fastcall*)(void*);
    using Construct = void* (__fastcall*)(void*,const SelectedRefs*,void*);
    using Can = bool (__fastcall*)(void*,void*);
    using Post = bool (__fastcall*)(void*,void*,unsigned char);
    auto* queue=engine<Queue>(image,0xb8e400)(reinterpret_cast<void*>(clock));
    if (!queue) return failure("normal command queue unavailable");
    auto* command=engine<base::Allocate>(image,0x25a01dc)(0x48);
    if (!command) return failure("normal command allocation failed");
    auto* result=engine<Construct>(image,0x13f7840)(command,&input,reinterpret_cast<void*>(target->pointer));
    const auto at=reinterpret_cast<A>(command);
    Handle command_target{};
    std::vector<A> command_refs;
    const bool exact=result==command && typed(image,at,0x2a2d7a0) && read(at+0x40,command_target)
        && command_target==target_id && array(at+0x28,command_refs,count)
        && command_refs.size()==refs.size() && std::equal(refs.begin(),refs.end(),command_refs.begin());
    const auto destroy=engine<base::Destroy>(image,0xf012e0);
    if (!exact) {
        destroy(command,1);
        return failure("stock constructor did not preserve the frozen target and selected divisions");
    }
    const bool allowed=engine<Can>(image,0x1401070)(command,nullptr);
    const bool submitted=post&&allowed;
    const bool accepted=submitted&&engine<Post>(image,0x22c4250)(queue,command,0);
    if (!submitted) destroy(command,1);
    out << ",\"template_handle\":" << json_quote(handle(target_id)) << ",\"before\":";
    describe_links(out,selected);
    out << ",\"constructed_verified\":true,\"can_execute\":" << allowed
        << ",\"posted\":" << submitted << ",\"queue_accepted\":" << accepted
        << ",\"effect_verified\":null}";
    return out.str();
}

const char* __cdecl callback(A image,const char* payload) {
    thread_local std::string out;
    out=image==registered_image ? request(image,payload) : failure("image mismatch");
    return out.c_str();
}

DWORD WINAPI initialize(void*) {
    registered_image=reinterpret_cast<A>(GetModuleHandleW(nullptr));
    const auto image=registered_image;
    const auto bridge=GetModuleHandleW(L"iron_bridge.dll");
    const auto add=bridge ? reinterpret_cast<IronRegisterOperationFn>(GetProcAddress(bridge,"IronRegisterOperation")) : nullptr;
    if (!add) return 11;
    wchar_t executable[32768]{};
    if (!GetModuleFileNameW(nullptr,executable,32768)
        || game_build::identify(sidecar::hash_file(executable))!=&game_build::v1_19_5_0) return 12;
    if (!( sidecar::pin(image,0x1168ae0,"40534883ec50488bd9488d4c2430")
        && sidecar::pin(image,0xc07690,"48895c2410574883ec30803d707f")
        && sidecar::pin(image,0x2284870,"4883ec288b013d68120000762448")
        && sidecar::pin(image,0x25a01dc,"40534883ec20488bd9eb0f488bcb")
        && sidecar::pin(image,0x7171e0,"488b8188150000c3cccccccccccc")
        && sidecar::pin(image,0x2572db0,"40534883ec304c8b02488bd9498b")
        && sidecar::pin(image,0xb8e400,"488b8930050000488b0148ffa088")
        && sidecar::pin(image,0x22c4250,"48895c2408555657488dac2470ff")
        && sidecar::pin(image,0x13f7840,"48895c2410488974242048894c24")
        && sidecar::pin(image,0x11cb870,"48895c241048896c241856574154")
        && sidecar::pin(image,0x1d873b2,"e8890467ff4c8bf84533c0498bd7")
        && sidecar::pin(image,0x1401070,"48895c2410555657415441554156")
        && sidecar::pin(image,0x13fd690,"488bd0498bcde885dc8eff4180bd")
    )) return 13;
    if (!typed(image,image+0x2a2d7a0,0xf012e0)
        || !typed(image,image+0x2a2d7a0+9*sizeof(A),0x1401070)
        || !typed(image,image+0x2a2d7a0+10*sizeof(A),0x13fd5c0)) return 14;
    return add(operation,callback);
}
}

BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason==DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        const auto init=CreateThread(nullptr,0,iron::division_template_assignment::initialize,nullptr,0,nullptr);
        if (!init) return FALSE;
        CloseHandle(init);
    }
    return TRUE;
}

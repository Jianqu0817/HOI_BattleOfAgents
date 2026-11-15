// Reuse the actual existing fake image/normal command core, with an occupied slot.
#define main research_original_test_main
#include "research_focus_test_host.cpp"
#undef main
int main(int argc,char** argv) {
    setup();
    auto oldtech=mem(0x200),oldtemplate=mem(0x600);
    vtable(oldtech,0x29f17a0);vtable(oldtemplate,0x29b9f10);
    wr(oldtech+0x160,oldtemplate);text(oldtemplate+0x10,"old_technology");wr(slot+0x18,oldtech);
    const std::string mode=argc>1?argv[1]:"build";
    std::string command="build_research_replace 100 GER 0 old_technology basic_machine_tools";
    if(mode=="post")command="post_research_replace 100 GER 0 old_technology basic_machine_tools";
    if(mode=="stale")command="build_research_replace 100 GER 0 different_old basic_machine_tools";
    if(mode=="same")command="build_research_replace 100 GER 0 old_technology old_technology";
    if(mode=="empty")wr(slot+0x18,U(0));
    if(mode=="engine_reject")can=false;
    if(mode=="legacy")command="build_research 100 GER 0 - basic_machine_tools";
    const auto result=iron::command_research_focus(b,command);
    std::cout<<"{\"result\":"<<result<<",\"posts\":"<<posts<<",\"readback\":"<<iron::command_research_focus(b,"inspect GER")<<"}\n";
}
